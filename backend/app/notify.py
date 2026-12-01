"""Push notifications to guardians when a new alert opens.

Two senders, each active only when its keys are set:

  APNs (iPhone)  KINEON_APNS_KEY_FILE (.p8 key from the paid Apple Developer Program), KINEON_APNS_KEY_ID,
                 KINEON_APNS_TEAM_ID, KINEON_APNS_TOPIC (the app's bundle id), KINEON_APNS_SANDBOX=1 for
                 development builds
  FCM (Android)  KINEON_FCM_SERVICE_ACCOUNT (path to a Firebase service-account JSON file)

Without keys nothing is sent and each attempt is logged, so the guardian page and the apps' in-app checks still
work. The message names no patient and no health detail: "Kineon alert. Open Kineon to answer." The app fetches
the alert after sign-in.
shortcut: no retry queue and no removal of tokens the services report as dead; add both before real use.
"""
import base64
import json
import logging
import os
import time
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from app.schemas import Alert

log = logging.getLogger(__name__)
TITLE = "Kineon alert"
BODY = "Tremor-like movement has lasted a while. Open Kineon to answer."
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _jwt(header: dict, claims: dict, sign) -> str:
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{signing_input}.{_b64(sign(signing_input.encode()))}"


class Notifier:
    def __init__(self, env=os.environ, transport: httpx.BaseTransport | None = None):
        self.env = env
        self.transport = transport
        self._fcm_token: tuple[str, float] | None = None
        self.sent: list[dict] = []  # what was attempted, for logs and tests

    @property
    def apns_ready(self) -> bool:
        return all(self.env.get(k) for k in ("KINEON_APNS_KEY_FILE", "KINEON_APNS_KEY_ID", "KINEON_APNS_TEAM_ID",
                                             "KINEON_APNS_TOPIC"))

    @property
    def fcm_ready(self) -> bool:
        return bool(self.env.get("KINEON_FCM_SERVICE_ACCOUNT"))

    def _client(self, http2: bool = False) -> httpx.Client:
        return httpx.Client(timeout=10, http2=http2, transport=self.transport)

    # --- APNs: token-based auth, an ES256 JWT signed with the .p8 key
    def _apns_jwt(self) -> str:
        key = serialization.load_pem_private_key(Path(self.env["KINEON_APNS_KEY_FILE"]).read_bytes(), password=None)

        def sign(data: bytes) -> bytes:
            r, s = decode_dss_signature(key.sign(data, ec.ECDSA(hashes.SHA256())))
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")

        return _jwt({"alg": "ES256", "kid": self.env["KINEON_APNS_KEY_ID"]},
                    {"iss": self.env["KINEON_APNS_TEAM_ID"], "iat": int(time.time())}, sign)

    def _send_apns(self, token: str, alert: Alert) -> int:
        host = "api.sandbox.push.apple.com" if self.env.get("KINEON_APNS_SANDBOX") == "1" else "api.push.apple.com"
        body = {"aps": {"alert": {"title": TITLE, "body": BODY}, "sound": "default"}, "alert_id": alert.id}
        with self._client(http2=True) as c:
            r = c.post(f"https://{host}/3/device/{token}", json=body, headers={
                "authorization": f"bearer {self._apns_jwt()}", "apns-topic": self.env["KINEON_APNS_TOPIC"],
                "apns-push-type": "alert", "apns-priority": "10"})
        return r.status_code

    # --- FCM HTTP v1: OAuth2 access token from the service account, then messages:send
    def _fcm_access(self) -> tuple[str, str]:
        sa = json.loads(Path(self.env["KINEON_FCM_SERVICE_ACCOUNT"]).read_text(encoding="utf-8"))
        if self._fcm_token and self._fcm_token[1] > time.time() + 60:
            return self._fcm_token[0], sa["project_id"]
        key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
        now = int(time.time())
        assertion = _jwt({"alg": "RS256", "typ": "JWT"},
                         {"iss": sa["client_email"], "scope": FCM_SCOPE, "aud": sa["token_uri"], "iat": now,
                          "exp": now + 3600},
                         lambda data: key.sign(data, padding.PKCS1v15(), hashes.SHA256()))
        with self._client() as c:
            r = c.post(sa["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                              "assertion": assertion})
        r.raise_for_status()
        tok = r.json()["access_token"]
        self._fcm_token = (tok, now + int(r.json().get("expires_in", 3600)))
        return tok, sa["project_id"]

    def _send_fcm(self, token: str, alert: Alert) -> int:
        access, project = self._fcm_access()
        msg = {"message": {"token": token, "notification": {"title": TITLE, "body": BODY},
                           "data": {"alert_id": alert.id}, "android": {"priority": "high"}}}
        with self._client() as c:
            r = c.post(f"https://fcm.googleapis.com/v1/projects/{project}/messages:send", json=msg,
                       headers={"Authorization": f"Bearer {access}"})
        return r.status_code

    def new_alert(self, alert: Alert, tokens: list[tuple[str, str]]) -> list[dict]:
        """Send to every guardian device. Never raises: a failed push must not affect scoring."""
        results = []
        for platform, token in tokens:
            ready = self.apns_ready if platform == "apns" else self.fcm_ready
            entry = {"platform": platform, "alert_id": alert.id, "status": "not_configured"}
            if ready:
                try:
                    code = self._send_apns(token, alert) if platform == "apns" else self._send_fcm(token, alert)
                    entry["status"] = "sent" if code == 200 else f"http_{code}"
                except Exception as e:  # network, key or service errors
                    entry["status"] = f"error: {type(e).__name__}"
                    log.exception("push to %s failed", platform)
            else:
                log.info("push for alert %s not sent: %s keys not set", alert.id, platform)
            results.append(entry)
        self.sent.extend(results)
        return results
