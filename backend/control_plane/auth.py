from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

Role = Literal["patient", "guardian", "hospital"]
ROLES = {"patient", "guardian", "hospital"}


def reject(status: int, code: str):
    raise HTTPException(status, code)


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role
    organization: str | None
    expires_at: int

    def require(self, *roles: Role) -> None:
        if self.role not in roles:
            reject(403, "role_forbidden")


class OIDC:
    def __init__(
        self, issuer: str, audience: str, algorithm: str, role_claim: str,
        organization_claim: str, *, jwks_url: str = "", jwks_file: str = "",
    ):
        if urlsplit(issuer).scheme != "https" or not urlsplit(issuer).netloc or not audience:
            raise ValueError("OIDC requires an HTTPS issuer and an audience")
        if algorithm not in {"RS256", "ES256"}:
            raise ValueError("OIDC algorithm must be RS256 or ES256")
        if bool(jwks_url) == bool(jwks_file):
            raise ValueError("Configure exactly one OIDC JWKS source")
        self.issuer = issuer
        self.audience = audience
        self.algorithm = algorithm
        self.role_claim = role_claim
        self.organization_claim = organization_claim
        self.keys = {}
        self.remote = None
        if jwks_url:
            if urlsplit(jwks_url).scheme != "https" or not urlsplit(jwks_url).netloc:
                raise ValueError("OIDC JWKS URL must use HTTPS")
            self.remote = jwt.PyJWKClient(jwks_url, timeout=3)
        else:
            for item in json.loads(Path(jwks_file).read_text())["keys"]:
                if item.get("use", "sig") == "sig" and item.get("alg", algorithm) == algorithm:
                    self.keys[item["kid"]] = jwt.PyJWK.from_dict(item, algorithm)
            if not self.keys:
                raise ValueError("OIDC JWKS has no compatible signing keys")

    @classmethod
    def from_env(cls):
        return cls(
            os.environ["CONTROL_OIDC_ISSUER"], os.environ["CONTROL_OIDC_AUDIENCE"],
            os.environ.get("CONTROL_OIDC_ALGORITHM", "RS256"),
            os.environ.get("CONTROL_OIDC_ROLE_CLAIM", "kineon_role"),
            os.environ.get("CONTROL_OIDC_ORG_CLAIM", "kineon_org"),
            jwks_url=os.environ.get("CONTROL_OIDC_JWKS_URL", ""),
            jwks_file=os.environ.get("CONTROL_OIDC_JWKS_FILE", ""),
        )

    def verify(self, token: str) -> Principal:
        try:
            if len(token) > 8192:
                reject(401, "invalid_credentials")
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if not isinstance(kid, str) or not kid or header.get("alg") != self.algorithm:
                reject(401, "invalid_credentials")
            key = self.remote.get_signing_key(kid) if self.remote else self.keys[kid]
            if key.algorithm_name != self.algorithm:
                reject(401, "invalid_credentials")
            claims = jwt.decode(
                token, key.key, algorithms=[self.algorithm], issuer=self.issuer,
                audience=self.audience, options={"require": ["sub", "exp", "iss", "aud"]},
            )
        except (jwt.PyJWTError, KeyError, ValueError, TypeError, OverflowError):
            reject(401, "invalid_credentials")

        subject = claims["sub"]
        role = claims.get(self.role_claim)
        org = claims.get(self.organization_claim) if role == "hospital" else None
        if (not isinstance(subject, str) or not 1 <= len(subject) <= 255 or not subject.isprintable()
                or type(claims["exp"]) is not int):
            reject(401, "invalid_credentials")
        if not isinstance(role, str) or role not in ROLES:
            reject(403, "role_forbidden")
        if role == "hospital" and (not isinstance(org, str) or not 1 <= len(org) <= 255 or not org.isprintable()):
            reject(403, "hospital_unverified")
        return Principal(subject, role, org, int(claims["exp"]))

    def dependency(self):
        bearer = HTTPBearer(auto_error=False)

        def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
            if credentials is None:
                reject(401, "authentication_required")
            return self.verify(credentials.credentials)

        return authenticate
