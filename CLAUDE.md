# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

TremorTrack+ (Kineon): a tremor-tracking backend (FastAPI, Python 3.12+, uv) plus a React doctor dashboard and a Swift iPhone + Apple Watch app (`ios/`). It tracks tremor and never diagnoses; it abstains rather than guess. The Swift app is built against `contracts/openapi.json` and cannot be built or run on Linux: it needs Xcode on a Mac. On 1 Dec 2026 it ran on an iPhone 17 and an Apple Watch SE 3: watch windows reached the backend and were scored. Other features have not been checked one by one on a device. README.md holds status, known limits and env vars — keep it in sync when those change.

## Commands

Backend (run from `backend/`):

```
uv sync
uv run pytest                                   # all tests
uv run pytest tests/test_sense.py               # one file
uv run pytest tests/test_api.py -k export       # one test by name
uv run python -m app.store.seed                 # 14-day illustrative "demo-patient"
uv run uvicorn app.main:app --port 8000
```

Dashboard (run from `dashboard/`, backend on :8000; Vite proxies the dashboard's doctor, link, and verification routes):

```
npm run dev        # http://localhost:5173
npm run build      # tsc -b && vite build (this is the type check)
npm run lint       # oxlint
```

Contract regeneration — required after any route or schema change:

```
cd backend && PYTHONPATH=. uv run python ../scripts/dump_openapi.py
cd ../dashboard && npm run gen                  # regenerates src/api-types.ts
```

Training data and model (see `Model_Training.md`; training itself runs in Colab from `notebooks/kineon_training_colab.ipynb`):

```
cd backend && KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
cd backend && PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture        # -> data/training/
cd backend && PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic  # fake data, pipeline test only
```

PADS evaluation (dataset not in repo; download to `backend/data/pads/`):
`cd backend && PYTHONPATH=. python -I ../scripts/eval_pads.py data/pads [Task ...]`

iOS (Mac with Xcode 26+ only; run from `ios/`):

```
cd TremorKit && swift test                      # shared package, plain Foundation, no Xcode project needed
TREMORKIT_LIVE_URL=http://localhost:8000 swift test   # also runs LiveBackendTests; use a throwaway KINEON_DB
xcodegen                                        # regenerate TremorTrack.xcodeproj after editing project.yml
```

Android (JDK 17+ and Android SDK; run from `android/`, `local.properties` with `sdk.dir` is gitignored):

```
./gradlew :core:test                            # shared JVM module incl. ContractTest, no emulator
./gradlew test assembleDebug lintDebug          # all tests, debug APK, lint
KINEON_LIVE_URL=http://localhost:8000 ./gradlew :core:test   # also runs LiveBackendTest; use a throwaway KINEON_DB
```

Signing: copy `ios/Config/Local.xcconfig.example` to `Local.xcconfig` (gitignored) and set the team id and a unique bundle prefix. For a phone to reach the backend, start it with `--host 0.0.0.0`; only do that on a trusted network (no auth).

## Architecture

- **Contract flow:** `backend/app/schemas.py` (Pydantic) + routes in `backend/app/main.py` → `contracts/openapi.json` → `dashboard/src/api-types.ts` (generated, don't hand-edit) → re-exported as friendly aliases in `dashboard/src/api.ts`. The Swift app consumes the same JSON, so schema changes are cross-client breaking changes.
- **`main.py` holds all routes** and module-level singletons `store` (SQLite `Store`, path from `KINEON_DB`) and `signer` (Ed25519, `KINEON_SIGNING_KEY`). `backend/app/api/` is empty. Every route is implemented; a new route not yet built should raise the `_todo` 501 rather than be omitted, so the schema stays complete.
- **Scoring pipeline** (`app/sense/score.py`, `score_window`): quality gate (sample rate ≥25 Hz, ≥5 s, flatline, clipping, HF artefact) → activity separation by spectral shape (narrow stable 3–12 Hz peak = tremor; broad/wandering = `voluntary_movement`) → 0–100 score with confidence band from three sub-windows. Refusals return `status: "insufficient_data"` with a `reason`; clients must never show these as zero.
- **Training pipeline:** `app/capture.py` (capture mode, off unless `KINEON_CAPTURE_DIR`; `/v2/capture/label` sets the label per patient id; lines carry a pseudonymous participant code, not the patient id) → `scripts/build_training_set.py` → Colab notebook. `app/sense/features.py` is the one feature extractor for training and future live inference; bump `FEATURE_VERSION` when a definition changes. `app/sense/model_gate.py` loads an exported model when `KINEON_MODEL` is set and decides tremor / `voluntary_movement` / `uncertain_activity` for watch windows after the quality checks; it never overrides a quality refusal and falls back to the rules on any load error (`GET /v2/model` reports it). Test fixtures: `tests/fixtures/make_model_fixtures.py`. A new refusal reason needs wording in Swift `ScoreText`, Kotlin `ScoreDisplay` and the dashboard's `REASONS`.
- **Downstream of scores:** `twin/baseline.py` (rolling median of last 200 good windows), `store/db.py` (single-file SQLite store: scores, doses, review labels, calm episodes, consents, exports, audit log), `calm.py` (Calm Mode decision rules — distinct from `voice/calm.py`, which is the ElevenLabs TTS client), `report/summary.py` (en/hi/kn text + disclaimers) and `report/render.py` (PDF/CSV/PNG).
- **Doctor access:** saved doctor routes use the clinic key. Live sharing also needs a link approved by the phone and confirmed by the doctor. The phone’s approved readings and medical record are filed by patient ID. The illustrative patient can be opened without credentials.
- **Export trust chain:** the clinic key authorizes the dashboard to export saved history. The export is hashed with SHA-256, and the signed digest is saved and returned in `X-Report-Digest`. `GET /v1/verify/{digest}` checks it. The dashboard hashes files in the browser for verification.

## iOS app (`ios/`)

- **Targets** (`project.yml`, XcodeGen; the `.xcodeproj` is generated, edit the YAML): `TremorTrack` (iPhone app with the watch app embedded), `TremorTrackPhoneOnly` (same app, no watch, for installing before the watch is registered), `TremorTrackWatch`, and the `TremorKit` Swift package.
- **`TremorKit`** is shared, plain Foundation so `swift test` runs on macOS: Codable mirrors of the backend schemas, `APIClient`, `WindowBuffer`/`WindowSampler`, `PhoneTest`, `Outbox` (on-disk retry queue; readings are never dropped silently, doses are kept when it is full), `WatchWire` (watch to phone payloads) and `ScoreDisplay` (a refused window always reads "Not enough data", never zero).
- **Only the iPhone talks to the backend.** The watch sends windows and doses over WatchConnectivity (`transferUserInfo`). `AppModel` saves watch windows before uploading them for scoring and keeps a local copy of scored history and synced doses. The watch runs under an `HKWorkoutSession` with fallbacks. `AllDayRecorder` uses `CMSensorRecorder` for all-day data with no heart rate or gyroscope.
- **Contract rule:** every model lists its wire keys in a `CodingKeys` enum, and `ContractTests` compares them with `contracts/openapi.json`. After a backend schema change, regenerate the contract, then update `Models.swift` and run the contract test.
- **Demo-only features:** `LoginView` keeps a local account. Live approval sends a copy of `MedicalInfo` to the saved patient file. The patient can send an updated copy while sharing. `TremorReport` exports an unsigned PDF/PNG from the phone. The dashboard issues signed reports.
- **Emergency features:** `EmergencyContactView` (SOS screen on Summary, emergency contacts in Account) places calls only through the system dialer, to each contact and the regional emergency number (112/911/999/000). `HealthBasicsView` is the sign-up step "About your health": date of birth, writing hand, diagnosis, most-affected side and one emergency contact are required; it saves to Medical Details. Emergency contacts are part of `MedicalInfo.sharedRecord`, so live-sharing approval sends them to the backend with the rest of the record.
- Anything built from `SyntheticSignal` must be labelled "Simulated signal" on screen.
- `docs/` holds the video voiceover scripts, `watch-feasibility.md` (what is built and what is not on the watch), `model-moats-and-positioning.md` (model plan, competitors, moats and pitch claims), `labeling.md` (labelling rules for training recordings) and the two step-by-step training guides, `laptop-a-data-and-backend.md` (recording, backend, deploy) and `laptop-b-training.md` (Colab training).

## Android app (`android/`)

- A Kotlin port of the iPhone app, built against the same `contracts/openapi.json`. Gradle (AGP 9, Kotlin 2.2), modules `:core` and `:app`. It builds and passes its JVM tests and lint, but has not run on a phone or emulator yet.
- **`:core`** (`com.kineon.tremorkit`) is plain Kotlin/JVM, the twin of `TremorKit`: `@Serializable` models with explicit `@SerialName`s, `ApiClient` (OkHttp), `WindowBuffer`/`WindowSampler`, `PhoneTest` (StateFlow phases), `Outbox` (JSON file, same rules), `ScoreDisplay`, `SetupInput`, `SyntheticSignal` (same SplitMix64 sequence as Swift). Keep Swift and Kotlin behaviour in step when changing either.
- **Contract rule:** `ContractTest` compares every model's serial names in `contractModels` with `contracts/openapi.json`. After a backend schema change, update `Models.kt` as well as `Models.swift`.
- **`:app`** (`com.kineon.tremortrack`, Compose): `AppModel` (state, persistence in `filesDir`/SharedPreferences, 30 s retry while in the foreground), `PhoneMotionSource` (`SensorManager`, m/s² ÷ 9.80665 → g, 20 000 µs requested, real rate measured), `LiveTremor`, `MedicalInfo` (mapped to `MedicalRecord` for links), `ReportExport` (unsigned PDF/PNG via `PdfDocument`). Charts are hand-drawn on Compose `Canvas`. `EmergencyScreens.kt` has the SOS sheet and emergency contacts, and sign-up has the required "About your health" step, matching iOS.
- No watch on Android: readings come from the phone test and live recording. Emulators use a synthetic signal, labelled "Simulated signal". `PhoneTest.MIN_SAMPLE_RATE_HZ` (45 Hz) is a `shortcut:` threshold that needs real phones.

## Conventions

- Tuning knobs are module-level constants at the top of each file (e.g. thresholds in `sense/score.py`, `calm.py`). Untuned/provisional choices are marked with `shortcut:` comments explaining what needs real data — preserve and update these when changing thresholds.
- Tests use synthetic, seeded accelerometer windows from `backend/tests/synth.py` (50 Hz, in g, gravity on z). `tests/conftest.py` forces an in-memory DB, temp signing key and voice cache, and strips `ELEVENLABS_*` env vars — tests must never hit the real API or files.
- The demo patient is invented and flagged `illustrative` everywhere; keep that flag surfaced in any new view or export.
- Hindi/Kannada strings are machine-written and unreviewed; the PDF is English-only (fonts can't render Indic scripts).
- Saved doctor routes use a clinic key. Live routes also require a patient-approved link. Legacy patient data is accessible without identity verification. Use synthetic data on a trusted network.
- Untracked files in the repo root (a demo-plan spreadsheet, a PDF brief, a CSV export) are the user's working files. Don't commit or delete them.
