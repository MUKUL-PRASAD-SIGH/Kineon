import json
from pathlib import Path
from time import time
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from control_plane import db
from control_plane.auth import OIDC
from control_plane.main import create_app
from control_plane.relay import Frame, MAX_FRAME, RECEIPT, RECEIPT_TIMEOUT
from reference_clients.endpoint_crypto import FixtureCrypto

ISSUER = "https://illustrative.kineon.invalid"
AUDIENCE = "kineon-tests"


class World:
    def __init__(self, client, app, sign):
        self.client, self.app, self.sign = client, app, sign
        self.devices = {}
        self.tokens = {}
        self.crypto = FixtureCrypto()

    def add(self, name, role):
        self.tokens[name] = self.sign(name, role)
        self.devices[name] = self.call(name, "POST", "/devices", expected=201)

    def call(self, name, method, path, body=None, expected=200):
        headers = {"Authorization": f"Bearer {self.tokens[name]}"} if name else {}
        response = self.client.request(method, "/v1" + path, headers=headers, json=body)
        assert response.status_code == expected, response.text
        assert response.headers.get("cache-control") == "no-store"
        if response.content:
            return response.json()

    def enable(self, enabled=True):
        return self.call("patient", "PUT", "/guardians/eligibility/guardian", {"enabled": enabled})

    def pairing(self, expected=201):
        return self.call("patient", "POST", "/guardian-pairings", {
            "guardian": "guardian", "device_id": self.devices["patient"]["id"],
        }, expected=expected)

    def claim(self, invitation, name, method, *, expected=200):
        return self.call(name, "POST", f"/{method}/claim", {
            "token": invitation["token"], "device_id": self.devices[name]["id"],
        }, expected=expected)

    def guardian_grant(self):
        self.enable()
        invitation = self.pairing()
        self.claim(invitation, "guardian", "guardian-pairings")
        return self.call("patient", "POST", f"/guardian-pairings/{invitation['id']}/approve", expected=201)

    def consultation(self, mode="physical", appointment_id=None, expected=201, **overrides):
        body = {"mode": mode, "patient": "patient", "device_id": self.devices["hospital"]["id"], **overrides}
        if appointment_id:
            body["appointment_id"] = appointment_id
        return self.call("hospital", "POST", "/consultations", body, expected=expected)

    def socket(self, name, **overrides):
        return self.client.websocket_connect("/v1/relay", headers={
            "Authorization": f"Bearer {self.tokens[name]}",
            "X-Kineon-Device": self.devices[name]["id"],
            "X-Kineon-Device-Credential": self.devices[name]["credential"],
            **overrides,
        })

    def frame(self, grant, kind=1, message=None):
        name = {1: "guardian_file", 2: "guardian_measurement", 3: "hospital_snapshot"}[kind]
        return Frame(kind, UUID(grant["id"]), message or uuid4(), self.crypto.envelope(name))

    def connection(self, name):
        with self.app.state.sessions() as session:
            return session.get(db.RelayConnection, UUID(self.devices[name]["id"]))


@pytest.fixture
def world(tmp_path: Path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="test-key", use="sig", alg="RS256")
    jwks = tmp_path / "jwks.json"
    jwks.write_text(json.dumps({"keys": [jwk]}))

    def sign(subject, role, **overrides):
        claims = {
            "iss": ISSUER, "aud": AUDIENCE, "sub": subject, "exp": int(time()) + 3600,
            "kineon_role": role, "kineon_org": "verified-clinic",
        }
        return jwt.encode(claims | overrides, key, algorithm="RS256", headers={"kid": "test-key"})

    app = create_app(
        oidc=OIDC(ISSUER, AUDIENCE, "RS256", "kineon_role", "kineon_org", jwks_file=str(jwks)),
        database_url=f"sqlite:///{tmp_path / 'metadata.sqlite3'}", testing=True,
    )
    db.Base.metadata.create_all(app.state.sessions.kw["bind"])
    with TestClient(app) as client:
        fixture = World(client, app, sign)
        for name, role in (
            ("patient", "patient"), ("another_patient", "patient"), ("guardian", "guardian"),
            ("another_guardian", "guardian"), ("hospital", "hospital"), ("another_hospital", "hospital"),
        ):
            fixture.add(name, role)
        yield fixture


def status(socket, expected):
    assert socket.receive_json()["status"] == expected


def closed(socket, code):
    with pytest.raises(WebSocketDisconnect) as exc:
        socket.receive_bytes()
    assert exc.value.code == code


def test_oidc_roles_and_isolated_demo_routes(world):
    assert world.call(None, "GET", "/devices", expected=401)["error"]["code"] == "authentication_required"
    for claim in ({"iss": "https://wrong.invalid"}, {"aud": "wrong"}, {"exp": int(time()) - 1}):
        world.tokens["forged"] = world.sign("patient", "patient", **claim)
        world.call("forged", "GET", "/devices", expected=401)
    world.tokens["forged"] = world.sign("unverified-hospital", "hospital", kineon_org=None)
    world.call("forged", "POST", "/devices", expected=403)
    world.tokens["forged"] = world.sign("patient", "hospital")
    world.call("forged", "GET", "/devices", expected=403)
    world.call("guardian", "POST", "/appointments", {
        "device_id": world.devices["guardian"]["id"], "patient": "patient",
    }, expected=403)
    world.call("another_hospital", "POST", "/consultations", {
        "mode": "physical", "patient": "patient", "device_id": world.devices["hospital"]["id"],
    }, expected=404)
    assert world.client.get("/health/ready").json() == {"status": "ok"}
    for path in (
        "/v1/windows", "/v1/patients/patient/timeline", "/v1/phone-test",
        "/v1/patients/patient/export", "/v1/patients/patient/capture",
    ):
        assert world.client.post(path, json={}).status_code == 404
    with pytest.raises(WebSocketDisconnect):
        with world.socket("guardian", **{"X-Kineon-Device-Credential": "wrong"}):
            pytest.fail("Connected with incorrect device credential")
    assert world.connection("guardian") is None


def test_connection_metadata_tracks_reconnects_and_reconciles_interrupted_worker(world):
    with world.socket("patient"):
        first = world.connection("patient")
        assert first is not None
        assert first.disconnected_at is None
        previous_peer = world.app.state.relay.connections[first.device_id]
        with pytest.raises(WebSocketDisconnect):
            with world.socket("patient"):
                pytest.fail("Accepted a duplicate connection")
        assert world.connection("patient").session_id == first.session_id

    ended = world.connection("patient")
    assert ended.disconnected_at >= first.connected_at
    assert ended.disconnect_reason == "client_disconnected"

    with world.socket("patient"):
        second = world.connection("patient")
        assert second.session_id != first.session_id
        world.app.state.relay._finish_connection(previous_peer, "transport_error")
        assert world.connection("patient").disconnected_at is None
    assert world.connection("patient").session_id == second.session_id

    stale_session = uuid4()
    with world.app.state.sessions.begin() as session:
        session.add(db.RelayConnection(
            device_id=UUID(world.devices["guardian"]["id"]), session_id=stale_session, connected_at=db.now() - 1,
        ))
    world.app.state.relay.recover_connections()
    recovered = world.connection("guardian")
    assert recovered.session_id == stale_session
    assert recovered.disconnected_at >= recovered.connected_at
    assert recovered.disconnect_reason == "relay_restarted"
    assert world.connection("patient").disconnect_reason == "client_disconnected"


def test_guardian_toggle_pairing_wrong_account_expiry_and_replay(world, monkeypatch):
    world.pairing(expected=403)
    world.enable()
    invitation = world.pairing()
    assert world.call("guardian", "GET", "/grants") == []
    world.call("patient", "POST", f"/guardian-pairings/{invitation['id']}/approve", expected=409)
    world.claim(invitation, "another_guardian", "guardian-pairings", expected=404)
    world.claim(invitation, "guardian", "guardian-pairings")
    world.claim(invitation, "guardian", "guardian-pairings", expected=409)
    world.call("another_patient", "POST", f"/guardian-pairings/{invitation['id']}/approve", expected=404)
    world.enable(False)
    world.enable()
    world.call("patient", "POST", f"/guardian-pairings/{invitation['id']}/approve", expected=403)
    expired = world.pairing()
    monkeypatch.setattr(db, "now", lambda: expired["expires_at"])
    world.claim(expired, "guardian", "guardian-pairings", expected=410)
    assert world.call("patient", "GET", f"/guardian-pairings/{expired['id']}")["state"] == "expired"


@pytest.mark.parametrize("toggle", [True, False])
def test_guardian_online_only_receipts_bounds_and_revocation(world, toggle, monkeypatch):
    grant = world.guardian_grant()
    assert world.call("another_guardian", "GET", "/grants") == []
    frame = world.frame(grant)
    with world.socket("patient") as patient:
        patient.send_bytes(frame.encode())
        status(patient, "recipient_unavailable")
        assert world.call("patient", "GET", "/grants")[0]["forwarded_at"] is None
        with world.socket("guardian") as guardian, world.socket("another_guardian") as stranger:
            arbitrary = Frame(1, frame.grant_id, frame.message_id, b"rejected-test-payload")
            patient.send_bytes(arbitrary.encode())
            status(patient, "clinical_traffic_blocked")
            stranger.send_bytes(frame.encode())
            status(stranger, "forbidden")
            patient.send_bytes(frame.encode())
            status(patient, "forwarded")
            # A queued offline copy would appear before this deliberately sent measurement.
            assert guardian.receive_bytes() == frame.encode()
            receipt = Frame(RECEIPT, frame.grant_id, frame.message_id, b"").encode()
            stranger.send_bytes(receipt)
            status(stranger, "forbidden")
            patient.send_bytes(receipt)
            status(patient, "forbidden")
            measurement = world.frame(grant, 2)
            patient.send_bytes(measurement.encode())
            status(patient, "backpressure")
            guardian.send_bytes(receipt)
            status(guardian, "receipt_recorded")
            patient.send_bytes(frame.encode())
            status(patient, "duplicate")
            patient.send_bytes(measurement.encode())
            status(patient, "forwarded")
            assert guardian.receive_bytes() == measurement.encode()
            forwarded = world.call("patient", "GET", "/grants")[0]["forwarded_at"]
            monkeypatch.setattr(db, "now", lambda: forwarded + RECEIPT_TIMEOUT)
            final_measurement = world.frame(grant, 2)
            patient.send_bytes(final_measurement.encode())
            status(patient, "forwarded")
            assert guardian.receive_bytes() == final_measurement.encode()
            stranger.send_bytes(b"x" * (MAX_FRAME + 1))
            closed(stranger, 1009)
            if toggle:
                world.enable(False)
            else:
                world.call("patient", "POST", f"/grants/{grant['id']}/revoke")
            closed(patient, 4403)
            closed(guardian, 4403)
            for name in ("patient", "guardian"):
                assert world.connection(name).disconnect_reason == "grant_revoked"
                assert world.connection(name).disconnected_at is not None
    with world.socket("patient") as patient:
        patient.send_bytes(frame.encode())
        status(patient, "forbidden")
    assert world.call("patient", "GET", f"/guardian-pairings/{grant['pairing_id']}")["state"] == "revoked"


@pytest.mark.parametrize("mode", ["physical", "remote"])
def test_hospital_invitation_binding_and_fixed_snapshot(world, mode):
    appointment_id = None
    if mode == "remote":
        appointment = world.call("hospital", "POST", "/appointments", {
            "patient": "patient", "device_id": world.devices["hospital"]["id"],
        }, expected=201)
        appointment_id = appointment["id"]
        world.consultation(mode, appointment_id, expected=409)
        world.call("another_patient", "POST", f"/appointments/{appointment_id}/confirm", expected=404)
        world.call("patient", "POST", f"/appointments/{appointment_id}/confirm")
        world.consultation(mode, appointment_id, patient="another_patient", expected=404)

    invitation = world.consultation(mode, appointment_id)
    world.claim(invitation, "another_patient", "consultations", expected=404)
    consultation = world.claim(invitation, "patient", "consultations")
    assert consultation["hospital_organization"] == "verified-clinic"
    world.claim(invitation, "patient", "consultations", expected=409)
    snapshot = uuid4()
    approval = {"snapshot_id": str(snapshot)}
    path = f"/consultations/{invitation['id']}/approve"
    world.call("another_patient", "POST", path, approval, expected=404)
    world.call("hospital", "POST", path, approval, expected=403)
    grant = world.call("patient", "POST", path, approval, expected=201)
    world.call("patient", "POST", path, approval, expected=409)
    with world.socket("patient") as patient, world.socket("hospital") as hospital:
        patient.send_bytes(world.frame(grant, 3).encode())
        status(patient, "forbidden")
        patient.send_bytes(world.frame(grant, 2).encode())
        status(patient, "forbidden")
        frame = world.frame(grant, 3, snapshot)
        patient.send_bytes(frame.encode())
        status(patient, "forwarded")
        assert hospital.receive_bytes() == frame.encode()
        hospital.send_bytes(Frame(RECEIPT, frame.grant_id, snapshot, b"").encode())
        status(hospital, "receipt_recorded")
        patient.send_bytes(frame.encode())
        status(patient, "snapshot_already_forwarded")
    assert world.call("hospital", "GET", "/grants")[0]["receipt_at"] is not None
    world.call("another_hospital", "GET", f"/consultations/{invitation['id']}", expected=404)


def test_expired_remote_invite_reissued_and_cancelled_invite_denied(world, monkeypatch):
    appointment = world.call("hospital", "POST", "/appointments", {
        "patient": "patient", "device_id": world.devices["hospital"]["id"],
    }, expected=201)
    appointment_id = appointment["id"]
    world.call("patient", "POST", f"/appointments/{appointment_id}/confirm")
    first = world.consultation("remote", appointment_id)
    monkeypatch.setattr(db, "now", lambda: first["expires_at"])
    world.claim(first, "patient", "consultations", expected=410)
    second = world.consultation("remote", appointment_id)
    assert world.call("patient", "GET", f"/consultations/{first['id']}")["appointment_id"] == appointment_id
    world.call("hospital", "POST", f"/appointments/{appointment_id}/cancel")
    world.claim(second, "patient", "consultations", expected=409)


def test_tokens_and_validation_do_not_leak(world, caplog):
    world.enable()
    invitation = world.pairing()
    raw_token = invitation["token"]
    notification = "n" * 43
    body = {"device_id": world.devices["patient"]["id"], "token": notification}
    registration = world.call("patient", "POST", "/notification-tokens", body, expected=201)
    assert world.call("patient", "POST", "/notification-tokens", body, expected=201) == registration
    world.call("guardian", "DELETE", f"/notification-tokens/{registration['id']}", expected=404)
    marker = "rejected-clinical-field"
    assert world.call("patient", "POST", "/notification-tokens", {**body, "payload": marker}, 422) == {
        "error": {"code": "invalid_request"},
    }
    world.call("patient", "POST", "/notification-tokens", {**body, "payload": marker * 1024}, 413)
    world.claim(invitation, "guardian", "guardian-pairings")
    with world.app.state.sessions() as session:
        assert session.scalar(select(db.Pairing)).token_digest != raw_token
        assert session.scalar(select(db.Notification)).token_digest != notification
        record = session.get(db.Device, UUID(world.devices["patient"]["id"]))
        assert record.credential_digest != world.devices["patient"]["credential"]
        assert all(secret not in caplog.text for secret in [raw_token, notification, marker])
    world.call("patient", "DELETE", f"/notification-tokens/{registration['id']}", expected=204)
