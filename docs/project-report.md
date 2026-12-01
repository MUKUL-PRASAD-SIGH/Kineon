# Kineon / TremorTrack+ Project Report

- **Snapshot date** 1 December 2026
- **Repository baseline** `main` at `d4b3d97` plus the local privacy-first control plane and PostgreSQL relay metadata changes

## Executive summary

Kineon is a tremor-tracking prototype designed for people with Parkinson’s and their care teams in India. The working demo captures motion from a phone or Apple Watch, checks whether the signal can support a reading, and turns accepted windows into scores, trends, and reviewable reports. It includes a React clinician dashboard, iOS and watchOS apps, an Android app, and a reproducible model-training pipeline. The current scoring scale is experimental, and diagnosis and treatment decisions remain with clinicians. [Project overview](../README.md) · [Project plan](../KINEON_PLAN.md)

A separate privacy-first control plane now implements authenticated Guardian pairing, patient-approved hospital consultations, and a live relay for encrypted illustrative fixtures. PostgreSQL holds authorization and connection metadata. The mobile apps and dashboard currently use the demo API. The private sharing workflow has been tested with reference clients, and the relay blocks real clinical payloads pending cryptographic review. [Control-plane guide](control-plane.md) · [Reference clients](../backend/reference_clients/simulate.py)

## System architecture

```mermaid
flowchart LR
    Watch["Apple Watch"] --> iPhone["iPhone app"]
    iPhone --> Demo["Demo FastAPI API"]
    Android["Android app"] --> Demo
    Dashboard["React clinician dashboard"] --> Demo
    Demo --> Score["Quality checks and tremor scoring"]
    Demo --> SQLite[("Demo SQLite store")]
    Demo --> Capture["Opt-in labelled motion capture"]
    Capture --> Training["Training-set builder and Colab notebook"]
    Training -.->|Optional ONNX model| Score

    Patient["Patient reference endpoint"] <--> Relay["Privacy-first control plane and live relay"]
    Relay <--> Guardian["Guardian reference endpoint"]
    Relay <--> Hospital["Hospital reference endpoint"]
    Relay --> Metadata[("PostgreSQL metadata")]
    Hospital --> Retention[("Hospital simulator records")]
```

The demo API runs from `app.main:app` and serves the existing client contract. The control plane runs from `control_plane.main:create_app` and has its own deployment image and REST contract. The hospital store in the diagram belongs to the simulator. Clinical records remain outside the control-plane database. The Rust NeuroSense crate is available as a host library and CLI. The apps and demo backend continue to use the Python scoring path. [Demo contract](../contracts/openapi.json) · [Control-plane contract](../contracts/control-plane.openapi.json) · [NeuroSense](../core/neurosense/README.md)

## What has been built

### Tremor scoring, trends, and Calm Mode

- The Python scorer checks the sample rate, window length, and signal quality before interpreting the accelerometer data. It uses spectral energy and a stable peak in the 3–12 Hz tremor band, then maps accepted readings to a 0–100 score. The display band estimates variation across sub-windows. A refused window is shown as “Not enough data” or an activity-specific message. The minimums in the core scorer are 25 Hz and five seconds. [Scorer](../backend/app/sense/score.py) · [API contract](../contracts/openapi.json)
- The demo backend maintains a personal baseline from the last 200 eligible windows, a longitudinal timeline, dose records, and a clinician review queue. The illustrative seed provides 14 days of invented readings and a synthetic patient file. [Baseline](../backend/app/twin/baseline.py) · [Demo store](../backend/app/store/db.py) · [Seed data generator](../backend/app/store/seed.py)
- Calm Mode evaluates configured rules, records episodes and outcomes, and supports a haptic breathing flow. A voice endpoint can return English, Hindi, or Kannada audio when configured. A local voice cache supports pre-recorded demo audio. The trigger thresholds are provisional and a live ElevenLabs request remains unverified. [Calm rules](../backend/app/calm.py) · [Voice adapter](../backend/app/voice/calm.py)

### Clinician dashboard and local demo API

- The dashboard opens saved illustrative patient files, charts the score history and dose events, displays patient-supplied medical details, and supports review and report workflows. The clinic-key and six-digit-code flow lets a patient approve a live session. Recently shared readings move into historical views, and approved copies can be retained in the demo SQLite store. [Dashboard source](../dashboard/src) · [Demo routes](../backend/app/main.py)
- The demo backend produces narrative summaries in English, Hindi, and Kannada. It supports consent-gated PDF, CSV, and PNG export with audit records. The backend hashes the exported bytes with SHA-256 and signs the digest with Ed25519. The dashboard can verify a file by hashing it in the browser and checking its digest against the service. PDF rendering is English-only, and the translated narrative text awaits native-speaker review. [Report rendering](../backend/app/report/render.py) · [Report summaries](../backend/app/report/summary.py) · [Signing](../backend/app/trust/signing.py)
- Model status and capture-label endpoints support the training workflow. The dashboard’s labeller helps annotate deliberate recording sessions. Direct upload, raw capture, clinic-key access, and SQLite-backed medical records are part of the local demo deployment. [Capture module](../backend/app/capture.py) · [Labeller](../dashboard/src/Labeller.tsx)

### iPhone and Apple Watch

- The SwiftUI iPhone app supports Patient and Guardian screens, same-phone patient-code linking, health details and onboarding, emergency contacts and dialer-based SOS, phone tremor tests, history, dose logging, offline reading and upload workflows, doctor sharing controls, and local report and chart exports. Device-local email or phone sign-in supports passwords stored as salted PBKDF2-SHA256 hashes in the device-only Keychain. Guardian linking remains local to the phone. [iPhone source](../ios/TremorTrack) · [Local accounts](../ios/TremorTrack/LocalAccounts.swift)
- watchOS supports motion capture during a tracking session, score display relayed through the iPhone, dose logging, and Calm Mode. All-day capture uses delayed accelerometer batches from the system sensor recorder. The complication opens Kineon. Watch windows from an Apple Watch SE 3 reached the scoring backend through an iPhone 17 on 1 December 2026, according to the repository record. Other device checks, including battery use, sustained capture, offline retries, and role flows, remain open. [Watch source](../ios/TremorTrackWatch) · [Watch feasibility](watch-feasibility.md) · [Hardware record](../README.md)

### Android

The Kotlin and Jetpack Compose app includes Patient and Guardian screens, passwordless local demo accounts, phone tremor testing, live recording, history and an upload queue, medication and medical details, SOS, clinic sharing controls, and PDF or chart export. The repository records successful Android builds, JVM tests, lint, and API client checks against a local backend. Emulator and physical-device validation are open. Upload retries currently rely on the app running, and a Wear OS app is future work. [Android source](../android) · [Android handover](../KINEON_PLAN.md#android-status-and-handover)

### Native NeuroSense core

The Rust crate implements the rule-based scorer, rolling baseline, and Calm Mode logic for host use. It provides a JSON command-line interface and a versioned C interface for scoring and freeing results. Synthetic parity fixtures check the Rust outputs against the frozen Python behavior, including refusal reasons and numeric tolerances. Native app integration and a native model runtime remain open. [NeuroSense README](../core/neurosense/README.md) · [Parity tests](../core/neurosense/tests/python_reference.rs)

### Privacy-first control plane and PostgreSQL

| Area | Implemented behavior |
| --- | --- |
| Identity | OIDC issuer, audience, and signature validation with configurable signing keys. Patient, Guardian, and hospital role checks. Hospital endpoints require an organization claim. Relay handshakes also require a registered device credential. |
| Guardian access | The patient enables an emergency contact, issues a short-lived QR token, and approves the Guardian’s claim. The resulting device-bound grant permits a medical file and processed measurements. Eligibility changes and grant revocation invalidate access and close affected sockets. |
| Hospital access | A hospital can issue a patient-bound QR token for a physical visit. A remote visit requires a confirmed appointment. The patient approves one snapshot for a specific hospital endpoint. The hospital simulator retains the approved record in its own SQLite store. A later snapshot requires fresh approval. |
| Relay | One worker routes directly to online devices using in-memory socket state. Frames are bounded at 65,536 bytes. The relay reports backpressure or an unavailable recipient and records authorized receipts. Offline messages are discarded by the relay. |
| Persistent metadata | Alembic migrations create tables for identities, devices, eligibility, pairings, appointments, consultations, grants, notifications, audit events, and relay connections. The latest connection per device stores its session ID, timestamps, and disconnect reason. Reconnect replaces that row. Worker startup reconciles interrupted sessions. A disconnect-time storage failure can leave an incomplete row until reconnect or startup. |
| Security gate | The relay accepts only the three configured encrypted synthetic fixtures. Notification delivery is mocked. Token and credential digests are stored for verification. Connection rows exclude network addresses, payloads, tokens, and credentials. |

The control-plane image isolates the legacy demo routes, and its migrations leave the demo SQLite store alone. The existing mobile and dashboard clients have no control-plane integration yet. [Deployment and relay guide](control-plane.md) · [ORM schema](../backend/control_plane/db.py) · [Relay migration](../backend/migrations/versions/0002_relay_connections.py)

## Model training and data readiness

1. **Capture and label.** Opt-in demo capture writes labelled windows as NDJSON. The recording guides define activity labels, participant identifiers, and the handoff between the recording and training laptops. [Recording guide](laptop-a-data-and-backend.md) · [Labelling rules](labeling.md)
2. **Build datasets.** The training-set builder turns recordings into a feature CSV, a resampled waveform archive, and a manifest. The shared Python extractor versions the 15 engineered features used for training and backend inference. [Dataset builder](../scripts/build_training_set.py) · [Feature extractor](../backend/app/sense/features.py)
3. **Compare models.** The Colab notebook compares the rules baseline, XGBoost, and Oxford ssl-wearables using participant-held-out evaluation. It reports activity-specific false tremor rates, tremor recall, abstention, and average precision. It exports model files, metadata, and a comparison report. The notebook now packages the ssl-wearables ONNX model in a single file. [Training guide](../Model_Training.md) · [Notebook](../notebooks/kineon_training_colab.ipynb)
4. **Load a candidate.** The optional ONNX gate checks model metadata and applies only to eligible watch windows. Signal-quality checks still run first. Phone tests and model-load failures use the rules. The demo exposes model status through `GET /v2/model`. [Model gate](../backend/app/sense/model_gate.py)

The documented dry run used 480 synthetic windows from six simulated participants. All three candidates ran, XGBoost won the synthetic comparison, and both learned models loaded into the backend gate. This establishes pipeline operation under synthetic inputs. The repository records no completed training or validation on a real Kineon cohort. Rules have been exercised on synthetic signals and PADS, while the score scale and everyday-activity false-positive rates still need device and clinician validation. The training guide records data and pretrained-weight licence constraints. [Dry-run record](laptop-b-training.md#progress) · [Data and model terms](../Model_Training.md#data-sources-and-licences)

## Verification

| Check | Evidence at this snapshot |
| --- | --- |
| Python backend | **144 tests passed** on the combined workspace. Coverage includes scoring, legacy API behavior, model fixtures, training capture, and privacy-first sharing and connection metadata. One Starlette test-client deprecation warning was emitted. |
| Dashboard | Production build and lint passed. |
| Rust core | **6 tests passed**, including Python parity fixtures. |
| PostgreSQL and relay | The isolated Compose run upgraded to Alembic revision `0002_relay_connections` with existing device and grant rows preserved. The Guardian and both hospital simulator flows passed. A forced API restart confirmed that session metadata survives process loss, is reconciled on startup, and is replaced on reconnect. |
| iPhone and watch | Repository-reported hardware smoke test on iPhone 17 and Apple Watch SE 3 confirmed watch-to-backend scoring. This report did not rerun Swift tests or native hardware checks. |
| Android | Repository-reported build, JVM, lint, and local API checks. This report did not rerun Android checks. Emulator and physical-device flows remain open. |
| Model pipeline | Repository-reported synthetic Colab run and backend loading of the exported ONNX candidates. Real-cohort performance remains unverified. |

## Open work and deployment boundaries

- **Clinical sharing** requires approval of an audited endpoint encryption protocol and library, native client integration, and validation with the deployment’s OIDC provider and verified hospital identities. Live observability and backup checks remain pending. Offline relay delivery and EHR/FHIR integration are deferred.
- **Clinical evidence** requires consented real-world recordings, participant-held-out evaluation on the target devices, and comparison of score behavior with clinician assessments. The current rules can confuse regular voluntary movement with tremor. The Calm Mode thresholds and local-language text require review.
- **Device validation** still covers iOS and watchOS flows beyond the documented wrist-to-backend check, plus Android emulator and phone testing. Sustained sampling, battery behavior, interrupted uploads, and long-running recording remain open.
- **Operational separation** keeps the legacy backend and demo accounts for illustrative workflows. Motion capture and the legacy medical-record store can contain sensitive data if pointed at real inputs. The privacy-first deployment is independently packaged, and the relay’s illustrative-only gate remains in effect.

## Runbooks and repository map

| Need | Starting point |
| --- | --- |
| Run the local demo API and dashboard | [README](../README.md#run-the-local-demo) |
| Configure PostgreSQL, OIDC, Compose, and the reference clients | [Control-plane guide](control-plane.md) |
| Record motion and prepare a training dataset | [Recording guide](laptop-a-data-and-backend.md) |
| Run the notebook and load an exported model | [Training guide](../Model_Training.md) |
| Build native clients and check device readiness | [Native setup](../README.md#run-the-local-demo) · [Watch feasibility](watch-feasibility.md) · [Android handover](../KINEON_PLAN.md#android-status-and-handover) |
| Inspect the two API surfaces | [Demo OpenAPI](../contracts/openapi.json) · [Control-plane OpenAPI](../contracts/control-plane.openapi.json) |
