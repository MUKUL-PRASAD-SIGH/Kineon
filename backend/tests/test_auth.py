"""Sign-in for patients and guardians, guardian linking, and push notifications on new alerts."""
import json
from datetime import UTC, datetime, timedelta

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient

import app.main as main
from app.sense import history
from app.auth import check_password, hash_password, normalise_code
from app.notify import Notifier
from tests.synth import FS, window

client = TestClient(main.app)


def _register(email, role="patient", pid=None, password="correct-horse"):
    body = {"email": email, "password": password, "role": role}
    if pid:
        body["patient_id"] = pid
    return client.post("/v2/auth/register", json=body)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_passwords_are_salted_and_checked():
    a, b = hash_password("same-password"), hash_password("same-password")
    assert a != b and a.startswith("scrypt$")
    assert check_password("same-password", a) and not check_password("other", a) and not check_password("x", "junk")


def test_register_login_me_and_logout():
    r = _register("Asha@Example.com", pid="auth-p1")
    assert r.status_code == 201 and r.json()["account"]["email"] == "asha@example.com"
    assert _register("asha@example.com", pid="auth-p2").status_code == 409  # same email
    assert _register("other@example.com", pid="auth-p1").status_code == 409  # same patient id
    assert _register("x@example.com", role="guardian", pid="auth-p3").status_code == 422
    assert _register("y@example.com", role="patient").status_code == 422
    assert _register("short@example.com", pid="auth-p4", password="short").status_code == 422

    assert client.post("/v2/auth/login", json={"email": "asha@example.com", "password": "wrong"}).status_code == 401
    token = client.post("/v2/auth/login", json={"email": "ASHA@example.com", "password": "correct-horse"}).json()["token"]
    me = client.get("/v2/auth/me", headers=_h(token)).json()
    assert me["role"] == "patient" and me["patient_id"] == "auth-p1"
    assert client.post("/v2/auth/logout", headers=_h(token)).status_code == 204
    assert client.get("/v2/auth/me", headers=_h(token)).status_code == 401


def test_guardian_links_with_a_one_time_code_and_the_patient_can_remove_them():
    p = _h(_register("pat@example.com", pid="auth-link").json()["token"])
    g = _h(_register("guard@example.com", role="guardian").json()["token"])
    other = _h(_register("other-guard@example.com", role="guardian").json()["token"])

    assert client.get("/v2/patients/auth-link/alerts", headers=g).status_code == 403  # not linked yet
    assert client.post("/v2/patients/auth-link/guardian-invites", headers=g).status_code == 403  # only the patient
    code = client.post("/v2/patients/auth-link/guardian-invites", headers=p).json()["code"]
    assert len(code) == 8 and normalise_code(f" {code[:4].lower()}-{code[4:]} ") == code

    linked = client.post("/v2/guardian/links", json={"code": code.lower()}, headers=g).json()
    assert linked["patients"] == ["auth-link"]
    assert client.post("/v2/guardian/links", json={"code": code}, headers=other).status_code == 400  # single use
    assert client.post("/v2/guardian/links", json={"code": code}, headers=p).status_code == 403  # patients can't
    assert client.get("/v2/patients/auth-link/alerts", headers=g).status_code == 200

    (info,) = client.get("/v2/patients/auth-link/guardians", headers=p).json()
    assert info["email"] == "guard@example.com"
    assert client.delete(f"/v2/patients/auth-link/guardians/{info['id']}", headers=p).status_code == 204
    assert client.get("/v2/patients/auth-link/alerts", headers=g).status_code == 403


def test_expired_invites_are_refused():
    p = _h(_register("exp@example.com", pid="auth-exp").json()["token"])
    g = _h(_register("exp-g@example.com", role="guardian").json()["token"])
    from app import auth
    code, code_hash, _ = auth.new_invite_code()
    main.store.add_guardian_invite(code_hash, "auth-exp", datetime.now(UTC) - timedelta(minutes=1))
    assert client.post("/v2/guardian/links", json={"code": code}, headers=g).status_code == 400
    assert p  # the patient account exists


def test_live_phone_reading_is_scoped_to_the_enabled_pair_and_device(monkeypatch):
    pid = "auth-live-phone"
    patient = _register("live-p@example.com", pid=pid).json()
    guardian = _register("live-g@example.com", role="guardian").json()
    other = _register("live-other@example.com", role="guardian").json()
    p, g, o = [_h(account["token"]) for account in (patient, guardian, other)]
    url = f"/v2/patients/{pid}/live-phone-reading"
    trends_url = f"/v2/patients/{pid}/live-phone-trends"
    mock_url = f"/v2/patients/{pid}/illustrative-live-phone-trends"
    invites = f"/v2/patients/{pid}/guardian-invites"
    for headers in (g, o):
        code = client.post(invites, headers=p).json()["code"]
        assert client.post("/v2/guardian/links", headers=headers, json={"code": code}).status_code == 200

    assert client.get(url, headers=g).status_code == 403
    assert client.get(mock_url, headers=p).status_code == 404
    device_key = "d" * 64
    monkeypatch.setenv("KINEON_LIVE_PHONE_PATIENT_ID", pid)
    monkeypatch.setenv("KINEON_LIVE_PHONE_GUARDIAN_ID", guardian["account"]["id"])
    monkeypatch.setenv("KINEON_LIVE_PHONE_DEVICE_HASH", main._h(device_key))
    assert client.get(url).status_code == 401
    assert client.get(url, headers=o).status_code == 403
    assert client.get(trends_url, headers=o).status_code == 403
    assert client.get(mock_url, headers=o).status_code == 403
    assert client.get(url, headers=g).json() is None
    assert client.get(trends_url, headers=g).json() == []
    preview = client.get(mock_url, headers=g)
    assert preview.status_code == 200 and preview.headers["Cache-Control"] == "no-store"
    mock_days = preview.json()
    assert len({row["day"][:7] for row in mock_days}) == 4
    assert len({row["average_score"] for row in mock_days}) > 7
    assert client.get(mock_url, headers=p).json() == mock_days
    assert client.get(trends_url + "?months=true", headers=g).json() == []
    assert client.get(url, headers=g).json() is None

    at = datetime.now(UTC)
    motion = {"patient_id": pid, "sample_rate_hz": FS, "source": "phone",
              "accel": window(tremor_hz=5, tremor_amp=0.1).tolist()}
    headers = {"X-Patient-Device-Key": device_key}
    expected = client.post("/v1/windows", headers=headers, json=motion | {"started_at": at.isoformat()})
    assert expected.status_code == 200
    assert expected.json()["tremor_score"] is not None
    later = (at + timedelta(seconds=10)).isoformat()
    assert client.post("/v1/windows", json=motion | {"started_at": later}).status_code == 200
    assert client.post("/v1/phone-test", headers=headers, json=motion | {"started_at": later}).status_code == 200
    assert client.post("/v1/windows", headers={"X-Patient-Device-Key": "e" * 64},
                       json=motion | {"started_at": later}).status_code == 200

    result = client.get(url, headers=g)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert datetime.fromisoformat(result.json()["at"]) == at
    assert result.json()["result"] == expected.json()
    assert result.json()["sample_rate_hz"] == FS
    assert result.json()["sample_count"] == len(motion["accel"])
    refused = client.post("/v1/windows", headers=headers, json=motion | {
        "started_at": at.isoformat(), "accel": motion["accel"][:20],
    })
    assert refused.json()["status"] == "insufficient_data"
    score = expected.json()["tremor_score"]
    for age in (7, 35):
        past = at - timedelta(days=age)
        assert client.post("/v1/windows", headers=headers,
                           json=motion | {"started_at": past.isoformat()}).status_code == 200
    trend = client.get(trends_url, headers=g)
    assert trend.headers["Cache-Control"] == "no-store"
    assert trend.json() == [{
        "day": (at - timedelta(days=7)).date().isoformat(), "windows": 1, "scored_windows": 1,
        "average_score": score, "min_score": score, "max_score": score,
    }, {
        "day": at.date().isoformat(), "windows": 2, "scored_windows": 1,
        "average_score": score, "min_score": score, "max_score": score,
    }]
    monthly = client.get(trends_url + "?months=true", headers=g).json()
    assert [row["day"] for row in monthly] == [
        (at - timedelta(days=35)).date().isoformat(),
        (at - timedelta(days=7)).date().isoformat(),
        at.date().isoformat(),
    ]
    assert client.delete(f"/v2/patients/{pid}/guardians/{guardian['account']['id']}", headers=p).status_code == 204
    assert client.get(url, headers=g).status_code == 403
    assert client.get(trends_url, headers=g).status_code == 403
    assert client.get(mock_url, headers=g).status_code == 403


# --- push notifications


def _keys(tmp_path):
    p8 = tmp_path / "AuthKey.p8"
    p8.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    rsa_pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    sa = tmp_path / "firebase.json"
    sa.write_text(json.dumps({"project_id": "kineon-test", "client_email": "push@kineon-test.iam.example",
                              "private_key": rsa_pem, "token_uri": "https://oauth2.googleapis.com/token"}))
    return {"KINEON_APNS_KEY_FILE": str(p8), "KINEON_APNS_KEY_ID": "KEY123", "KINEON_APNS_TEAM_ID": "TEAM456",
            "KINEON_APNS_TOPIC": "org.kineon.TremorTrack", "KINEON_APNS_SANDBOX": "1",
            "KINEON_FCM_SERVICE_ACCOUNT": str(sa)}


def test_a_new_alert_pushes_to_linked_guardians_through_apns_and_fcm(tmp_path, monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "ya29.test", "expires_in": 3600})
        return httpx.Response(200, json={})

    notifier = Notifier(env=_keys(tmp_path), transport=httpx.MockTransport(handler))
    monkeypatch.setattr(main, "notifier", notifier)

    class Now:  # run the background push inline so the test can check it
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(main.threading, "Thread", Now)

    pid = "auth-push"
    p = _h(_register("push-p@example.com", pid=pid).json()["token"])
    g = _h(_register("push-g@example.com", role="guardian").json()["token"])
    code = client.post(f"/v2/patients/{pid}/guardian-invites", headers=p).json()["code"]
    client.post("/v2/guardian/links", json={"code": code}, headers=g)
    assert client.post("/v2/auth/me/push-tokens", json={"platform": "apns", "token": "a" * 64}, headers=g).status_code == 204
    client.post("/v2/auth/me/push-tokens", json={"platform": "fcm", "token": "fcm-token-123"}, headers=g)

    t0 = datetime.now(UTC)
    for i in range(history.MIN_RECEIVED + 4):  # one long episode: only the first alert pushes, the rest extend it
        client.post("/v1/windows", json={"patient_id": pid, "started_at": (t0 + timedelta(seconds=10 * i)).isoformat(),
                                         "sample_rate_hz": FS, "source": "watch",
                                         "accel": window(tremor_hz=5, tremor_amp=0.1, seed=i).tolist()})
    assert [s["status"] for s in notifier.sent] == ["sent", "sent"]
    apns = next(r for r in seen if r.url.host == "api.sandbox.push.apple.com")
    assert apns.url.path == "/3/device/" + "a" * 64 and apns.headers["apns-topic"] == "org.kineon.TremorTrack"
    assert apns.headers["authorization"].startswith("bearer ") and apns.headers["authorization"].count(".") == 2
    body = json.loads(apns.content)
    assert body["aps"]["alert"]["title"] == "Kineon alert" and pid not in json.dumps(body)  # no patient id in a push
    fcm = next(r for r in seen if r.url.host == "fcm.googleapis.com")
    assert fcm.url.path == "/v1/projects/kineon-test/messages:send" and fcm.headers["authorization"] == "Bearer ya29.test"
    assert json.loads(fcm.content)["message"]["token"] == "fcm-token-123"


def test_without_keys_nothing_is_sent_and_nothing_breaks():
    n = Notifier(env={})
    from app.schemas import Alert
    a = Alert(id="a1", patient_id="p", started_at=datetime.now(UTC), ended_at=datetime.now(UTC), tremor_windows=3,
              mean_score=40, threshold=20, status="open")
    assert [r["status"] for r in n.new_alert(a, [("apns", "t" * 64), ("fcm", "token-xyz")])] == ["not_configured"] * 2
