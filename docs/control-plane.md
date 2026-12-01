# Privacy-first control plane

`control_plane.main:create_app` serves the OIDC-authenticated control plane. The existing `app.main:app` serves the illustrative local demo. The control-plane image contains only the control-plane code and PostgreSQL migrations. The legacy SQLite store and its API contract remain available for local demo clients. See the [REST contract](../contracts/control-plane.openapi.json).

## Configure the deployment

| Setting | Purpose |
| --- | --- |
| `CONTROL_OIDC_ISSUER` and `CONTROL_OIDC_AUDIENCE` | Expected HTTPS issuer and API audience. Configure the provider to issue signed JWT access tokens for this API. |
| `CONTROL_OIDC_JWKS_URL` or `CONTROL_OIDC_JWKS_FILE` | Exactly one HTTPS signing-key endpoint or mounted public JWKS file. A file change requires an API restart. |
| `CONTROL_OIDC_ALGORITHM` | `RS256` by default. `ES256` is also supported. Configure one algorithm per deployment. |
| `CONTROL_OIDC_ROLE_CLAIM` | Defaults to `kineon_role` and accepts `patient`, `guardian`, or `hospital`. |
| `CONTROL_OIDC_ORG_CLAIM` | Defaults to `kineon_org`. A hospital token requires a provider-verified organization identifier. |
| `CONTROL_DB_PASSWORD_FILE` and `CONTROL_POSTGRES_ADMIN_PASSWORD_FILE` | Compose paths to separate password files outside the repository. The service password must be readable by container UID 65532. |
| `CONTROL_HOST_PORT` | Loopback port for the API, defaulting to `8001`. |

The issuer must assign the hospital role and organization from verified membership. Use stable OIDC subjects and keep roles and organization bindings consistent for each subject. Run HTTPS and WSS at the ingress when exposing the service beyond loopback. Configure ingress and observability to omit authorization headers, device credentials, request and response bodies, and relay frames. The shipped service disables access logging and ships without tracing instrumentation. PostgreSQL stores a digest for each QR token, device credential, and notification registration. The mock notification adapter receives lifecycle events for registered devices and makes no external calls.

When database setup is authorized, run `docker compose up --build -d --wait` from the repository root with the settings above exported or passed through an external `--env-file`. Compose creates a dedicated database volume, runs Alembic in a one-shot service, and starts the API after the migration succeeds. The API readiness check queries the migrated schema. The relay requires one API worker and one API replica.

The cutover routes new control-plane clients to the new API and keeps the demo on its local entry point. Roll back by stopping the control-plane deployment and retaining its metadata volume. The initial Alembic downgrade drops the control-plane tables and is destructive. No clinical-data migration is part of this cutover.

## Authorize sharing

Register each endpoint with `POST /v1/devices`. Store the returned device ID and one-time credential at the endpoint. Use the authenticated account’s OIDC access token as the bearer token for REST calls.

- A patient enables an emergency contact’s OIDC subject with `PUT /v1/guardians/eligibility/{guardian}`. The patient issues a Guardian QR invitation, the Guardian claims it with a registered device, and the patient approves the pairing. The grant binds the two devices and permits a medical file and ongoing processed measurements. Turning eligibility off invalidates earlier invitations and active sharing. Revoking the grant ends the link. Either operation closes both ends of the active relay session.
- A hospital issues a physical-visit QR invitation bound to a patient subject and a hospital device. A remote invitation additionally requires a matching appointment confirmed by that patient. The patient claims the invitation with a registered device, checks the hospital organization and endpoint, and approves a snapshot UUID. The resulting grant permits a single forwarding attempt for that snapshot. Later material requires a fresh consultation and approval.
- Invitation tokens expire after five minutes. Claims are single-use. Render a QR containing only the token for in-person handoff or deliver the token privately for the remote flow. Send tokens in the claim request body.
- A hospital endpoint retains a received snapshot in its own clinical store. A later revocation closes Kineon relay access and leaves the hospital’s retained copy under the hospital’s control.

## Relay protocol

Connect to `/v1/relay` with `Authorization: Bearer <access-token>`, `X-Kineon-Device`, and `X-Kineon-Device-Credential`. One connection is allowed per device. An open connection expires with its access token.

PostgreSQL keeps the latest relay connection per device in `relay_connections`, including its random session ID, connection and disconnection timestamps, and a server-defined disconnect reason. A successful reconnect replaces the previous row. The worker reconciles incomplete rows at startup as `relay_restarted`. A storage failure during disconnect can leave an incomplete row until the next reconnect or startup. The in-memory routing table determines online availability. WebSocket frames, tokens, device credentials, and network addresses stay out of connection records.

Each binary message consists of one kind byte, the grant UUID in 16-byte network order, the message UUID in the same format, and the opaque encrypted envelope. The total maximum is 65,536 bytes. Kind `1` is the Guardian medical file, `2` is a processed measurement, and `3` is a consultation snapshot. For kind `3`, the message UUID must match the approved snapshot UUID. A recipient sends kind `4` with the matching identifiers and an empty body to record a receipt after it processes the envelope.

The relay returns JSON status and message ID for commands. `forwarded` means a socket write succeeded. `receipt_recorded` means the authorized recipient acknowledged the latest message on the grant. `recipient_unavailable` means there was no online recipient when routing the message. `backpressure` means the relay was busy or the previous Guardian message was still awaiting its receipt. `delivery_unknown` means a reserved send could not be confirmed. Only the latest message identifier and its forwarding and receipt timestamps are kept. There is no cloud mailbox or automatic resend. If delivery of a consultation snapshot is uncertain, the hospital can check its own retained copy before asking the patient for a fresh approval.

The relay accepts only the three built-in encrypted illustrative fixtures. It rejects every other envelope as `clinical_traffic_blocked`. The simulator’s public demo key operates only at the endpoints. Enabling clinical traffic requires a reviewed code change and approval of an audited endpoint protocol and library.

## Run the reference clients

From `backend/`, generate local illustrative OIDC identities in a fresh temporary directory:

```sh
simulation_dir="$(mktemp -d /tmp/kineon-simulation.XXXXXX)"
uv run python -m reference_clients.simulate identities "$simulation_dir"
```

For an authorized disposable Compose deployment, mount the generated `jwks.json` read-only into the API service and set `CONTROL_OIDC_JWKS_FILE` to its container path. Set `CONTROL_OIDC_ISSUER=https://illustrative.kineon.invalid` and `CONTROL_OIDC_AUDIENCE=kineon-control`. The generated access tokens expire after one hour. Run the simulator against that deployment:

```sh
uv run python -m reference_clients.simulate run "$simulation_dir" \
  --hospital-db "$simulation_dir/hospital.sqlite3"
```

The simulator exercises the Guardian and physical and remote hospital flows over HTTP and WebSocket. Its separate SQLite hospital store retains illustrative snapshots for verification.

### Android illustrative live relay

Build the Android debug app and use a control-plane deployment configured with the illustrative identities above. This feature uses the control plane separately from the FastAPI service used for ordinary Android history and alerts. Generate device-bound configuration from the same protected directory that contains the tokens.

```sh
uv run python -m reference_clients.android_relay "$simulation_dir" \
  --url "$control_plane_https_url" --ca-file "$staging_ca"
```

Omit `--ca-file` when the HTTPS certificate is publicly trusted. The relay requires HTTPS outside loopback. For a PC hotspot, use an HTTPS certificate whose subject alternative name matches the address the phones use. The example uses a dedicated staging CA. This CA applies only to the debug relay connection.

Use each phone's actual serial number and the package ID of its installed debug variant. Load each file into the matching app's private storage, then restart the apps.

```sh
adb -s "$patient_serial" shell "run-as $patient_package sh -c 'mkdir -p files && umask 077 && cat > files/guardian-relay-demo.json'" \
  < "$simulation_dir/patient-relay.json"
adb -s "$guardian_serial" shell "run-as $guardian_package sh -c 'mkdir -p files && umask 077 && cat > files/guardian-relay-demo.json'" \
  < "$simulation_dir/guardian-relay.json"
```

Open the Guardian home screen to see **Illustrative live relay**, then start a live recording on the Patient phone. Each completed window can send the fixed synthetic score. The Guardian shows the score and local receipt time and acknowledges the sample after saving it. Delivery is best effort while both apps are open. The existing relay acknowledges the recipient separately and does not give the sender a receipt, so this Android slice does not implement the plan's durable sender outbox or offline catch-up. The debug fixture contains no data from the triggering phone recording. The provisioning files contain expiring credentials and belong outside Git.

### Use a staging identity provider

Configure the staging provider to issue signed access tokens for the API audience. Use separate synthetic Patient, Guardian, and hospital identities, with the hospital organization claim assigned by the provider. Configure the control plane with that issuer and its HTTPS JWKS endpoint. Keep the API upstream private behind the TLS proxy, preserve WebSocket upgrades, and omit sensitive fields and bodies from proxy telemetry.

Save fresh access tokens in a protected `tokens.json` under the simulation directory. The JSON object has `patient`, `guardian`, and `hospital` keys. Use the verified OIDC `sub` values for the patient and Guardian flags.

```sh
uv run python -m reference_clients.simulate run "$simulation_dir" \
  --url "$staging_url" \
  --patient-subject "$patient_subject" --guardian-subject "$guardian_subject" \
  --hospital-db "$simulation_dir/hospital.sqlite3"
```

Add `--ca-file "$staging_ca_file"` for a private staging CA. The simulator uses that CA for both HTTPS and WSS. For a publicly trusted certificate, omit the flag to use the runtime’s default trust settings.

### Staging evidence and remaining checks

On 1 December 2026, an isolated loopback deployment used Keycloak 26.4.7, NGINX 1.28.3, and PostgreSQL 16. Keycloak issued access tokens for synthetic identities, and the API fetched verification keys from the remote JWKS endpoint. The NGINX listener served HTTPS and WSS. [Keycloak container guide](https://www.keycloak.org/server/containers) · [NGINX WebSocket proxy guide](https://nginx.org/en/docs/http/websocket.html)

| Check | Result |
| --- | --- |
| Identity and QR authorization | Wrong audience, missing hospital organization, wrong role, wrong-account claims, replay, and expiry were denied. Token expiry closed an established socket. The QR expiry check used an expired fixture timestamp. |
| Guardian relay | An offline recipient received no queued envelope. Withholding a receipt produced backpressure. Turning eligibility off closed both sockets and blocked forwarding after reconnect. The relay rejected an oversized frame and an envelope outside the fixture allowlist. |
| Consultations | Physical and remote sessions transferred one approved snapshot each. An unconfirmed appointment, a different snapshot identifier, and a repeated snapshot were rejected. The hospital simulator retained approved snapshots after grant revocation. |
| Restart recovery | Killing the API during an open socket left its metadata available for startup reconciliation as `relay_restarted`. |
| Privacy | The PostgreSQL dump and the API, database, proxy, and identity-provider logs contained none of the known credential, token, ciphertext, or rejected-payload markers used in the run. Backpressure evidence covers an unacknowledged message. Socket-buffer saturation remains untested. |

The deployment-provider configuration, native patient app integration, and trace inspection with the intended telemetry pipeline remain open. The loopback run had no trace exporter. Before enabling clinical traffic, the cryptographic review must cover endpoint authentication, key provisioning and rotation, and device-loss and revocation handling. The code continues to accept illustrative fixtures only.

Regenerate the REST contract from `backend/` with `PYTHONPATH=. uv run python ../scripts/dump_control_openapi.py`. Contract generation requires no database.
