"""Write the control-plane contract. Run from backend with PYTHONPATH set to '.'."""
import json
from pathlib import Path

from control_plane.auth import OIDC
from control_plane.main import build_app


def main():
    issuer = "https://contract.kineon.invalid"
    oidc = OIDC(issuer, "contract", "RS256", "kineon_role", "kineon_org", jwks_url=f"{issuer}/jwks")
    out = Path(__file__).resolve().parents[1] / "contracts" / "control-plane.openapi.json"
    out.write_text(json.dumps(build_app(oidc).openapi(), indent=2) + "\n")


if __name__ == "__main__":
    main()
