"""Provision two Android debug endpoints for the illustrative Guardian relay."""
import argparse
import json
import os
from pathlib import Path
import ssl
from urllib.parse import urlsplit

import httpx

from .simulate import SUBJECTS, Endpoint, pair_guardian


def provision(directory: Path, url: str, ca_file: Path | None) -> None:
    address = urlsplit(url)
    if not address.hostname or not (
        address.scheme == "https" or (address.scheme == "http" and address.hostname in {"127.0.0.1", "::1"})
    ):
        raise ValueError("Use an HTTPS relay URL, or HTTP on loopback for local testing.")
    if address.username is not None or address.password is not None:
        raise ValueError("The relay URL must not contain credentials.")
    roles = ("patient", "guardian")
    paths = {role: directory / f"{role}-relay.json" for role in roles}
    if any(path.exists() for path in paths.values()):
        raise FileExistsError("Use a fresh directory for Android relay configuration.")
    tokens = json.loads((directory / "tokens.json").read_text())
    tls = ssl.create_default_context(cafile=ca_file) if ca_file else None
    ca = ca_file.read_text() if ca_file else None
    with httpx.Client(base_url=url, timeout=5, verify=tls or True) as client:
        patient, guardian = (Endpoint(client, tokens[role]) for role in roles)
        grant = pair_guardian(patient, guardian, SUBJECTS["guardian"])
        for role, endpoint in zip(roles, (patient, guardian), strict=True):
            config = {
                "role": role,
                "url": url,
                "token": tokens[role],
                "device_id": endpoint.id,
                "credential": endpoint.relay_headers["X-Kineon-Device-Credential"],
                "grant_id": grant,
            }
            if ca:
                config["ca_certificate"] = ca
            fd = os.open(paths[role], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as output:
                json.dump(config, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Protected directory containing illustrative tokens.json")
    parser.add_argument("--url", required=True)
    parser.add_argument("--ca-file", type=Path, help="Trust a private staging CA for HTTPS and WSS")
    args = parser.parse_args()
    provision(args.directory, args.url, args.ca_file)
