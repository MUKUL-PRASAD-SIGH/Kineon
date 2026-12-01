"""Run the illustrative patient, Guardian, and hospital flows over HTTP and WebSocket."""
import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import sqlite3
import ssl
from time import time
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt
from websockets.sync.client import connect

from control_plane.relay import Frame, RECEIPT
from .endpoint_crypto import FixtureCrypto

ISSUER = "https://illustrative.kineon.invalid"
AUDIENCE = "kineon-control"
SUBJECTS = {"patient": "illustrative-patient", "guardian": "illustrative-guardian", "hospital": "illustrative-hospital"}


def write_identities(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_id = "illustrative-key"
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk.update(kid=key_id, alg="RS256", use="sig")
    tokens = {}
    for role, subject in SUBJECTS.items():
        claims = {
            "iss": ISSUER, "aud": AUDIENCE, "sub": subject,
            "exp": int(time()) + 3600, "kineon_role": role,
        }
        if role == "hospital":
            claims["kineon_org"] = "illustrative-clinic"
        tokens[role] = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": key_id})
    for filename, content, mode in (
        ("jwks.json", {"keys": [jwk]}, 0o644), ("tokens.json", tokens, 0o600),
    ):
        fd = os.open(directory / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, "w") as handle:
            json.dump(content, handle)


class Endpoint:
    def __init__(self, transport: httpx.Client, token: str, tls: ssl.SSLContext | None = None):
        self.transport = transport
        self.tls = tls
        self.headers = {"Authorization": f"Bearer {token}"}
        registration = self.request("POST", "/devices")
        self.id = registration["id"]
        self.relay_headers = {
            **self.headers, "X-Kineon-Device": self.id,
            "X-Kineon-Device-Credential": registration["credential"],
        }

    def request(self, method: str, path: str, body: dict | None = None):
        response = self.transport.request(method, f"/v1{path}", json=body, headers=self.headers)
        if response.is_error:
            raise RuntimeError(f"{method} failed ({response.status_code})")
        return response.json()

    def connect(self):
        url = urlsplit(str(self.transport.base_url))
        target = urlunsplit(("wss" if url.scheme == "https" else "ws", url.netloc, "/v1/relay", "", ""))
        options = {"ssl": self.tls} if url.scheme == "https" else {}
        return connect(target, additional_headers=self.relay_headers, open_timeout=5, close_timeout=1, **options)


def pair_guardian(patient: Endpoint, guardian: Endpoint, guardian_subject: str) -> str:
    patient.request("PUT", f"/guardians/eligibility/{guardian_subject}", {"enabled": True})
    pairing = patient.request("POST", "/guardian-pairings", {
        "guardian": guardian_subject, "device_id": patient.id,
    })
    guardian.request("POST", "/guardian-pairings/claim", {"token": pairing["token"], "device_id": guardian.id})
    return patient.request("POST", f"/guardian-pairings/{pairing['id']}/approve")["id"]


class HospitalRecords:
    def __init__(self, store: sqlite3.Connection):
        self.store = store
        store.execute("CREATE TABLE IF NOT EXISTS records (snapshot_id TEXT PRIMARY KEY, record TEXT NOT NULL)")

    def retain(self, snapshot_id: UUID, record: dict) -> None:
        with self.store:
            self.store.execute("INSERT INTO records VALUES (?, ?)", (str(snapshot_id), json.dumps(record)))

    def read(self, snapshot_id: UUID) -> dict:
        row = self.store.execute("SELECT record FROM records WHERE snapshot_id = ?", (str(snapshot_id),)).fetchone()
        return json.loads(row[0])


def expect_status(socket, expected: str) -> None:
    result = json.loads(socket.recv(timeout=5))
    if result["status"] != expected:
        raise RuntimeError(f"Expected {expected}, received {result['status']}")


def transfer(sender, recipient, frame: Frame, crypto: FixtureCrypto, retain=None) -> None:
    sender.send(frame.encode())
    expect_status(sender, "forwarded")
    received = Frame.parse(recipient.recv(timeout=5))
    if received != frame:
        raise RuntimeError("Received different envelope")
    record = crypto.open(received.payload)
    if record.get("illustrative") is not True:
        raise RuntimeError("Fixture is missing its illustrative label")
    if retain:
        retain(received.message_id, record)
    recipient.send(Frame(RECEIPT, received.grant_id, received.message_id, b"").encode())
    expect_status(recipient, "receipt_recorded")


def simulate(
    base_url: str, directory: Path, retention_db: Path, ca_file: Path | None = None, *,
    patient_subject: str = SUBJECTS["patient"], guardian_subject: str = SUBJECTS["guardian"],
) -> None:
    tokens = json.loads((directory / "tokens.json").read_text())
    crypto = FixtureCrypto()
    tls = ssl.create_default_context(cafile=ca_file) if ca_file else None
    with (
        httpx.Client(base_url=base_url, timeout=5, verify=tls or True) as http,
        closing(sqlite3.connect(retention_db)) as storage,
    ):
        patient, guardian, hospital = (Endpoint(http, tokens[role], tls) for role in SUBJECTS)
        guardian_grant = pair_guardian(patient, guardian, guardian_subject)
        first = Frame(1, UUID(guardian_grant), uuid4(), crypto.envelope("guardian_file"))
        with patient.connect() as sender:
            sender.send(first.encode())
            expect_status(sender, "recipient_unavailable")
            with guardian.connect() as recipient:
                transfer(sender, recipient, first, crypto)
                measurement = Frame(2, first.grant_id, uuid4(), crypto.envelope("guardian_measurement"))
                transfer(sender, recipient, measurement, crypto)
                patient.request("POST", f"/grants/{guardian_grant}/revoke")

        records = HospitalRecords(storage)
        for mode in ("physical", "remote"):
            target = {"patient": patient_subject, "device_id": hospital.id}
            if mode == "remote":
                appointment = hospital.request("POST", "/appointments", target)
                patient.request("POST", f"/appointments/{appointment['id']}/confirm")
                target["appointment_id"] = appointment["id"]
            visit = hospital.request("POST", "/consultations", {**target, "mode": mode})
            patient.request("POST", "/consultations/claim", {"token": visit["token"], "device_id": patient.id})
            snapshot = uuid4()
            grant = patient.request("POST", f"/consultations/{visit['id']}/approve", {"snapshot_id": str(snapshot)})
            frame = Frame(3, UUID(grant["id"]), snapshot, crypto.envelope("hospital_snapshot"))
            with ExitStack() as connections:
                sender = connections.enter_context(patient.connect())
                recipient = connections.enter_context(hospital.connect())
                transfer(sender, recipient, frame, crypto, records.retain)
                sender.send(frame.encode())
                expect_status(sender, "snapshot_already_forwarded")
            patient.request("POST", f"/grants/{grant['id']}/revoke")
            assert records.read(snapshot)["illustrative"] is True

    print("Illustrative Guardian and physical and remote hospital flows passed")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("identities")
    setup.add_argument("directory", type=Path)
    run = commands.add_parser("run")
    run.add_argument("directory", type=Path)
    run.add_argument("--url", default="http://127.0.0.1:8001")
    run.add_argument("--ca-file", type=Path, help="Trust a staging CA for HTTPS and WSS")
    run.add_argument("--patient-subject", default=SUBJECTS["patient"])
    run.add_argument("--guardian-subject", default=SUBJECTS["guardian"])
    run.add_argument("--hospital-db", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "identities":
        write_identities(args.directory)
    else:
        simulate(
            args.url, args.directory, args.hospital_db, args.ca_file,
            patient_subject=args.patient_subject, guardian_subject=args.guardian_subject,
        )


if __name__ == "__main__":
    main()
