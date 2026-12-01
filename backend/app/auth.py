"""Sign-in for patients, guardians and doctors.

Accounts have an email, a password and a role:
  patient   tied to one patient id (the id the phone uploads with)
  guardian  linked to patients through a one-time invite code the patient creates
  doctor    sees a patient only while that patient shares: a one-time code the patient creates, for the days they
            chose, with or without the medical record, revocable at any time (main.py doctor_file_access)

Passwords are hashed with scrypt (standard library) and a random salt per account. Sessions are random bearer
tokens, stored only as SHA-256 hashes, valid for SESSION_DAYS. Invite codes are 8 characters, single use, valid
for INVITE_HOURS, and stored hashed.

The clinic key still opens a file as before; the frozen /v1 routes and watch uploads are unchanged.
shortcut: no email verification, password reset or rate limiting yet; add them before real patients.
"""
import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

SESSION_DAYS = 30
INVITE_HOURS = 24
MIN_PASSWORD = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        **_SCRYPT, salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode())


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=32, n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(digest))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session_token() -> tuple[str, str, datetime]:
    """(token to give the client once, its hash to store, expiry)."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token), datetime.now(UTC) + timedelta(days=SESSION_DAYS)


def new_invite_code() -> tuple[str, str, datetime]:
    code = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(8))
    return code, token_hash(code), datetime.now(UTC) + timedelta(hours=INVITE_HOURS)


def normalise_code(code: str) -> str:
    return code.strip().upper().replace("-", "").replace(" ", "")


def may_access(account: dict, pid: str, guardian_patients: list[str]) -> bool:
    """A patient sees their own data; a guardian sees the patients they are linked to. Doctors use their own routes."""
    if account["role"] == "patient":
        return account["patient_id"] == pid
    return pid in guardian_patients
