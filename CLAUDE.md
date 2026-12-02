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

Training data and model (see `Model_Training.md` and the two laptop guides in `docs/`; training itself runs in Colab from `notebooks/kineon_training_colab.ipynb`):

```
cd backend && KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
cd backend && PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture        # -> data/training/
cd backend && PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic  # fake data, pipeline test only
cd backend && KINEON_MODEL=data/models/<model>.onnx uv run uvicorn app.main:app --port 8000  # GET /v2/model shows it
# Put a model on the iPhone (Rust NeuroSense embeds it), then refresh the parity fixtures and test:
cd backend && PYTHONPATH=. uv run --with onnx python ../scripts/export_neurosense_model.py data/models/<model>.onnx
cd backend && PYTHONPATH=. uv run python ../scripts/freeze_neurosense_model.py data/models/<model>.onnx
cd core/neurosense && cargo test --offline
```

PADS evaluation (dataset not in repo; download to `backend/data/pads/`):
`cd backend && PYTHONPATH=. python -I ../scripts/eval_pads.py data/pads [Task ...]`
Demo with a real patient (backend running): `cd backend && PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy`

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
- **Training pipeline:** `app/capture.py` (capture mode, off unless `KINEON_CAPTURE_DIR`; `/v2/capture/label` sets the label per patient id, with an optional look-alike `detail` tag that is refused on tremor labels; every label change is logged with its time and the builder labels windows by recording time; lines carry a pseudonymous participant code, not the patient id) -> `scripts/build_training_set.py` -> Colab notebook (rules vs XGBoost vs ssl-wearables, plus a look-alike report). `app/sense/features.py` is the one feature extractor for training and live inference; bump `FEATURE_VERSION` when a definition changes. `app/sense/model_gate.py` loads an exported model when `KINEON_MODEL` is set and decides tremor / `voluntary_movement` / `uncertain_activity` for watch windows after the quality checks; it never overrides a quality refusal and falls back to the rules on any load error (`GET /v2/model` reports it). `main._score` keeps each window's decision (model answer, probability, rules, label) in memory, latest 50 per patient id, for `GET /v2/model/recent`: the labeller's Model decisions table and the iPhone Summary's Model check card (iOS only, not ported to Android). Capture labels are restored from `labels.ndjson` on restart. Test fixtures: `tests/fixtures/make_model_fixtures.py`. A new refusal reason needs wording in Swift `ScoreText`, Kotlin `ScoreDisplay` and the dashboard's `REASONS`. Look-alikes and Apple Watch aliasing: `docs/false-positives.md`.
- **History-aware monitoring:** watch windows pass `app/sense/personal.py` (a tremor-like window matching the patient's own calibrated everyday movement is withheld as `voluntary_movement`; rest is never calibrated and a steady rhythm is never suppressed), then `app/sense/history.py` works in two stages: concern after 3 tremor-like windows (tremor or the model's "not sure") in 60 s, shown but nobody called; an alert only for a long, steady run (5 min look-back, at least 18 windows arrived, 70% tremor-like, no gap over 60 s, at least 6 confirmed, frequency within 1.5 Hz, or 3 separate bouts in 15 min with one rhythm) above max(10, own baseline + 15), and `store.record_episode` opens or extends an alert. `Store.history` reads watch windows only. Guardians answer alerts via `/v2/alerts/{id}/verdict`; doctors read `/v2/doctor/patients/{pid}/alerts`. `app/sense/daily.py` turns the history into one row per local day (`/v2/patients/{pid}/daily`, doctor twin under `/v2/doctor/`): worn, tremor and not-sure minutes, frequency, worst hour, bouts, alerts; shown by iOS `DailyViews.swift`, Android `ui/DailyCards.kt` and the dashboard's Daily summary table. `app/clinical.py` is the clinical replay for demos (off unless `KINEON_CLINICAL_REPLAY=1`): a real patient's recording cut from Monipar by `scripts/make_clinical_cases.py` plays through the watch path (`main._replay_window`, never into capture); keep the replay label on screen (`ReplayBanner` in iOS `ServerViews.swift`, Android `ui/ServerCards.kt`, dashboard `Guardian.tsx`). `app/sense/exam.py` is the guided exam (`/v2/patients/{pid}/exam`): observations for a clinician, never a diagnosis. Design and research: `docs/clinical-methods-and-pivot.md`.
- **Guardian emergencies:** `_watch_emergency` in `main.py` opens an emergency on the concern rule (3 tremor-like watch windows in 60 s), with the patient's last shared location while it is open; the patient can call it a false alarm and a guardian can answer it. Simulated windows posted as `simulated-<pid>` open a `simulated` emergency and are kept in memory only. Guardians poll one route, `GET /v2/patients/{pid}/live` (`GuardianLive`). Shared client logic and strings: TremorKit `Guardian.swift` (`GuardianWatch`, `GuardianText`). Spec for the Android port: `docs/guardian-app.md`.
- **Sign-in and push:** `app/auth.py` (patient, guardian and doctor roles; scrypt passwords, hashed 30-day bearer tokens, one-time guardian and doctor invite codes) with the `signed_in`/`patient_or_guardian`/`patient_self`/`doctor_account`/`doctor_file_access` dependencies in `main.py`. A doctor sees a patient only while a share is in force (`doctor_shares`: the patient's consent code, chosen days, optional medical record, revocable); `/v2/doctor/patients/{pid}/...` accepts that or the clinic key. Dashboard: `DoctorAccount.tsx` on the start page, `PatientView` with `doctorToken`; patients share in `/account` and the apps' Share with a doctor (iOS `DoctorShareSection`, Android `DoctorShareCard`); `app/notify.py` pushes a new alert to linked guardians via APNs/FCM when the `KINEON_APNS_*`/`KINEON_FCM_SERVICE_ACCOUNT` env vars are set (no PHI in the push); the team decided not to set up either, so push stays off and the in-app check below is how guardians see alerts. Apps: `ServerSession` + `ServerViews.swift` (iOS, uncompiled) and `ServerSession.kt` + `ui/ServerCards.kt` (Android) poll alerts every 30 s while the guardian card is open and show a local notification. Public and alert-derived training data: `scripts/import_pads.py`, `scripts/export_alert_windows.py`, `docs/public-datasets.md`.
- **Downstream of scores:** `twin/baseline.py` (rolling median of last 200 good windows), `store/db.py` (single-file SQLite store: scores, doses, review labels, calm episodes, consents, exports, audit log), `calm.py` (Calm Mode decision rules — distinct from `voice/calm.py`, which is the ElevenLabs TTS client), `report/summary.py` (en/hi/kn text + disclaimers) and `report/render.py` (PDF/CSV/PNG).
- **Doctor access:** a doctor account with the patient's consent share (above), or the clinic key for saved doctor routes. Live sharing also needs a link approved by the phone and confirmed by the doctor. The phone’s approved readings and medical record are filed by patient ID. The illustrative patient can be opened without credentials.
- **Clinic dashboard (`/clinic`, `dashboard/src/clinic/`):** a demo doctor dashboard beside the original one. A doctor account opens a shared patient's live file (new readings every 5 s via `GET /v2/doctor/patients/{pid}/readings?since=`), a **Visit summary** (`app/report/visit.py`: tremor share of judged time, by hour, after doses, before/after a change date, findings and caveats), zoomable trends (`ZoomChart.tsx`), the raw signal of any reading (`/readings/{id}/raw`) and signed exports (`/visit-export`: one-page PDF, interactive HTML, daily CSV; `app/report/visit_render.py`). Demo data: `scripts/seed_clinic_demo.py` (illustrative patient, a dose change, `--live`, `--emergency`) on a separate backend, never one with capture on; `KINEON_API=http://localhost:8001 npm run dev` points the dashboard at it.
- **Export trust chain:** the clinic key authorizes the dashboard to export saved history. The export is hashed with SHA-256, and the signed digest is saved and returned in `X-Report-Digest`. `GET /v1/verify/{digest}` checks it. The dashboard hashes files in the browser for verification.
- **Dashboard UI (`dashboard/src/`):** styling is three layers: `theme.css` (generated: every colour in `index.css`, `observability.css` and `clinic/clinic.css` is a `--c-<hex>` variable with a light value and an auto-flipped dark value under `:root[data-theme='dark']`; use these variables, never raw hex, in new CSS), then `index.css`, then `polish.css` (warm paper background, serif headings, motion, sign-in and auth-page styles; honours `prefers-reduced-motion`). `ThemeToggle.tsx` is the fixed top-right sun/moon button on every page; the choice is stored in `localStorage` (`kineon.theme`) and `index.html` sets `data-theme` before first paint. The doctor start page shows only **Log in** / **Sign up** buttons; each opens `#login` / `#signup` as its own page (`DoctorAccount.tsx`, form in `SignIn.tsx`, shared with `/account` and `/guardian`), and the clinic-key "Open a patient file" form (`Connect.tsx`) appears only once a doctor is signed in (a UI gate; the `/v1` clinic-key routes still accept the key directly). In a patient file each sidebar item is its own page chosen by the URL hash (`usePage()` in `Workspace.tsx`, `PAGES` in `PatientView.tsx`): overview, medical-record, summary (with the daily table), review, alerts, export. The Observability sidebar link opens in a new tab.
- **Observability (Brownie 3):** `app/observability.py` keeps completed `/v1` and `/v2` requests of the last 60 s in memory (route templates only, no patient ids or credentials; 4xx/5xx count as failures; active users are distinct verified accounts) and serves `GET /v2/observability/snapshot` behind its own key, `KINEON_OBSERVABILITY_KEY`. Dashboard page `/observability` (`Observability.tsx`) refreshes every 2 s, with a centred key-entry landing, metric cards, traffic bars, a busiest-routes panel and the recent-requests table. Memory is per process, so demo with one API worker; a built dashboard must forward the snapshot route to the API. Tests: `tests/test_observability.py`.

## iOS app (`ios/`)

- **Targets** (`project.yml`, XcodeGen; the `.xcodeproj` is generated, edit the YAML): `TremorTrack` (iPhone app with the watch app embedded), `TremorTrackPhoneOnly` (same app, no watch, for installing before the watch is registered), `TremorTrackPatientDemo` (phone only, always scores on the phone), `KineonGuardian` (a separate guardian app, `ios/KineonGuardian/`), `TremorTrackWatch`, and the `TremorKit` Swift package. `TremorTrack` and the Patient Demo link the Rust scorer (`NEUROSENSE`, `build/NeuroSense.xcframework` from `build-neurosense.sh`, so building them needs Rust with the iOS targets) and run on arm64 simulators only.
- **On-phone model:** `core/neurosense` ports the v2 features (`features.rs`, `dsp.rs` for the SciPy filters) and the model gate (`model.rs`, trees from `model/tremor_model.json`, embedded at build time). Its tests hold it to the backend: `tests/model_reference.rs` against `fixtures/python_model.jsonl`. Watch windows ask for the model (`NeuroSense.swift`); phone readings stay rules-only, as on the backend. The main app scores on the phone when the patient turns on Account → "Score on this iPhone" (`AppModel.scoreOnPhone`), with a history kept apart from the server's. Android's NeuroSense never asks for the model.
- **`TremorKit`** is shared, plain Foundation so `swift test` runs on macOS: Codable mirrors of the backend schemas, `APIClient`, `WindowBuffer`/`WindowSampler`, `PhoneTest`, `Outbox` (on-disk retry queue; readings are never dropped silently, doses are kept when it is full), `WatchWire` (watch to phone payloads) and `ScoreDisplay` (a refused window always reads "Not enough data", never zero).
- **Only the iPhone talks to the backend.** The watch sends windows and doses over WatchConnectivity (`transferUserInfo`). `AppModel` saves watch windows before uploading them for scoring and keeps a local copy of scored history and synced doses. The watch runs under an `HKWorkoutSession` with fallbacks. `AllDayRecorder` uses `CMSensorRecorder` for all-day data with no heart rate or gyroscope.
- **Roles:** The landing page (`RoleChooserView.swift`) offers Patient or Guardian, each with its own sign-in. Patient screens live in `ios/TremorTrack/Patient/`, guardian screens in `Guardian/`; shared pieces (`Components`, `LoginView`, `AppModel`) stay in the root. Both roles can stay signed in (`AppModel.activeRole`, `pickedRole`, `switchRole`). A guardian adds a patient with the six-digit code from `syncPatientRef`/`linkPatient`; this is local and not a backend identity or consent flow. Android mirrors this under `ui/patient/` and `ui/guardian/`. `AppearanceMenu` in `Components.swift` switches light/dark/match-iPhone and stores `AppModel.themeMode`. After moving or adding Swift files, run `xcodegen` and restore `TremorTrack.xcodeproj/xcshareddata/xcschemes` (`git checkout -- ios/TremorTrack.xcodeproj/xcshareddata`), because `project.yml` does not define shared schemes and xcodegen deletes them.
- **Contract rule:** every model lists its wire keys in a `CodingKeys` enum, and `ContractTests` compares them with `contracts/openapi.json`. After a backend schema change, regenerate the contract, then update `Models.swift` and run the contract test.
- **Demo-only features:** `LoginView` keeps a local account. Live approval sends a copy of `MedicalInfo` to the saved patient file. The patient can send an updated copy while sharing. `TremorReport` exports an unsigned PDF/PNG from the phone. The dashboard issues signed reports.
- **Emergency features:** `EmergencyContactView` (SOS screen on Summary, emergency contacts in Account) places calls only through the system dialer, to each contact and the regional emergency number (112/911/999/000). `HealthBasicsView` is the sign-up step "About your health": date of birth, writing hand, diagnosis, most-affected side and one emergency contact are required; it saves to Medical Details. Emergency contacts are part of `MedicalInfo.sharedRecord`, so live-sharing approval sends them to the backend with the rest of the record.
- Anything built from `SyntheticSignal` must be labelled "Simulated signal" on screen.
- **Simulated tremor demo:** the watch's Simulate page (`SimulationView.swift`) sends `SyntheticSignal.parkinsonLike` windows (5 Hz, with gyro) by message only, under `WatchWire.simulatedPatientId`. The phone (`AppModel.scoreSimulated`) posts them and messages the score back, without touching history or the Outbox. The backend scores any `simulated-` patient ID (`SIMULATED_PREFIX` in `main.py`) and keeps nothing: no store, capture, calibration or alerts. It is for people without a tremor to feel the rhythm and see detection, always disclosed as simulated.
- `docs/` holds `public-datasets.md` (which public datasets fit the model and why team recordings still decide), the video voiceover scripts, `watch-feasibility.md` (what is built and what is not on the watch), `model-moats-and-positioning.md` (model plan, competitors, moats and pitch claims), `labeling.md` (labelling rules for training recordings), `false-positives.md` (look-alikes research and the Apple Watch aliasing question), `clinical-methods-and-pivot.md` (clinical methods research, history-aware detection, guardian loop, guided exam) and the two step-by-step training guides, `laptop-a-data-and-backend.md` (recording, backend, deploy), `laptop-b-training.md` (Colab training) and `laptop-c-extra-recordings.md` (later recordings that depend on Laptop A's setup).

## Android app (`android/`)

- A Kotlin port of the iPhone app, built against the same `contracts/openapi.json`. Gradle (AGP 9, Kotlin 2.2), modules `:core` and `:app`. It builds and passes its JVM tests and lint, but has not run on a phone or emulator yet.
- **`:core`** (`com.kineon.tremorkit`) is plain Kotlin/JVM, the twin of `TremorKit`: `@Serializable` models with explicit `@SerialName`s, `ApiClient` (OkHttp), `WindowBuffer`/`WindowSampler`, `PhoneTest` (StateFlow phases), `Outbox` (JSON file, same rules), `ScoreDisplay`, `SetupInput`, `SyntheticSignal` (same SplitMix64 sequence as Swift). Keep Swift and Kotlin behaviour in step when changing either.
- **Contract rule:** `ContractTest` compares every model's serial names in `contractModels` with `contracts/openapi.json`. After a backend schema change, update `Models.kt` as well as `Models.swift`.
- **`:app`** (`com.kineon.tremortrack`, Compose): `AppModel` (state, persistence in `filesDir`/SharedPreferences, 30 s retry while in the foreground), `PhoneMotionSource` (`SensorManager`, m/s² ÷ 9.80665 → g, 20 000 µs requested, real rate measured), `LiveTremor`, `MedicalInfo` (mapped to `MedicalRecord` for links), `ReportExport` (unsigned PDF/PNG via `PdfDocument`). Charts are hand-drawn on Compose `Canvas`. `EmergencyScreens.kt` provides SOS and emergency-contact screens, and sign-up includes required health details, matching iOS.
- **Roles:** `ui/Root.kt` shows `RoleChooser` (Patient or Guardian) unless someone is already signed in. Patient screens are in `ui/patient/` (`PatientApp`, tabs, setup, medical, SOS), guardian screens in `ui/guardian/`. Shared theme, components, charts and parameterised `LoginScreen` stay in `ui/`; add `import com.kineon.tremortrack.ui.*` in files under the role folders. `AppModel` holds a separate `guardianAccount` and `guardianProfile`, plus `activeRole`/`pickedRole` and patient-code functions (`patientCode`, `linkPatient`, `linkedPatient`). Keep the role split in step with iOS; patient-code linking is local to the same phone.
- **Appearance and emergency UI:** `AppModel.themeMode` ("system", "light", "dark") drives `KineonTheme`; `AppearanceMenu` is the top-right button. SOS opens the system dialer, and sign-up includes health details and emergency contacts. These role and SOS flows have not been individually device-tested. Screens outside a Scaffold rely on the `Surface` in `Root` for text colour, so keep new top-level screens inside it.
- No watch on Android: readings come from the phone test and live recording. Emulators use a synthetic signal, labelled "Simulated signal". `PhoneTest.MIN_SAMPLE_RATE_HZ` (45 Hz) is a `shortcut:` threshold that needs real phones.

## Commit messages (wHACKiest Commit)

- Every commit message is `<prefix>: <description>` with exactly one of nine prefixes: `whack` (new feature), `unbreak` (bug fix), `tune` (performance, same output), `blueprint` (refactor, rename/move, structure, lockfiles, generated files), `polish` (frontend and visual: UI, styles, assets, fonts), `brainwave` (ML/AI: models, training, notebooks), `checkpoint` (tests), `experiment` (prototypes/spikes), `scribble` (docs). README.md has the table with examples.
- First line at most 72 characters, description at least 3 characters, no trailing period, never a bare `update`/`changes`/`wip`/`misc`/`stuff`/`fix`. Be specific: `whack: add google login`, not `update auth files`.
- One category per commit. If the staged change mixes categories (feature + tests + docs), split it into one commit per category, in this order: blueprint, whack, unbreak, brainwave, tune, polish, experiment, checkpoint, scribble.
- Pick the prefix by what the change does, not by the file type alone: a test file is always `checkpoint`, a docs-only change is `scribble`, images/CSS/Swift or Compose UI work is `polish`.
- The commit tool is `whackiest-commit/` (Python 3.10+, own venv: `cd whackiest-commit && uv venv --python 3.12 && uv pip install -e '.[dev]' && .venv/bin/pytest`). Every contributor runs `./whackiest-commit/setup.sh` once per clone: it installs the hooks from the committed `.pre-commit-config.yaml`, sets `core.editor` to the `whack-editor` shim and optionally stores a Gemini key in `~/.config/whackiest/env` (never in the repo). After that, commit from a terminal and let the hook suggest the message; do not use `--no-verify` (use `WHACKIEST_SKIP=1` for a one-off). `whack split` / `whack undo-split` handle mixed changes, `whack doctor` checks the setup, `whack replay` measures accuracy. Plan: `roadmap.md`; design: `whackiest-commit/docs/design.md`. Settings live in `.whackiest.yaml`.
- **Pull requests:** create a PR when asked, but never merge it (no `gh pr merge`, no auto-merge). Somebody else on the team merges.

## README generator (wHACKiest brownie challenge, part 2)

- `readme-action/` is a GitHub composite action (`action.yml`) around `readme_gen.py` (standard library only; optional Gemini summary via `GEMINI_API_KEY`, facts only, never source). `.github/workflows/readme.yml` runs it on push to `main`, on same-repo pull requests (the bot commits to the PR branch) and on manual dispatch. Part 1 is `whackiest-commit/`.
- It classifies the repo (ai-ml, fintech, web, devtool, mobile, general) by keyword scores, adds type-specific sections, and writes only between the visible `**Brownie 2 section start**` / `**Brownie 2 end**` marker lines. Never rewrite hand-written README text outside them; a README without markers gets one block after its intro. Placeholders say "Needs the team's input" instead of inventing content.
- Markers count only on a line of their own, so prose may mention them. The README is read whole (other files are scanned with a 20,000-character cap); an earlier cap on the README cut its tail on every bot run. If a bot commit deletes README lines, treat it as a bug.
- Tests: `backend/.venv/bin/python -m pytest readme-action/tests`. The bot commits as `scribble: refresh generated README sections`. The README has the setup steps and "How to show it" for the demo.

## Conventions

- Tuning knobs are module-level constants at the top of each file (e.g. thresholds in `sense/score.py`, `calm.py`). Untuned/provisional choices are marked with `shortcut:` comments explaining what needs real data — preserve and update these when changing thresholds.
- **Public data must look like the watch:** the watch sends gravity included at 50 Hz. PADS is gravity-free user acceleration at 100 Hz, so `import_pads.py` trims the 0.5 s start vibration, rebuilds gravity from the gyroscope (`app/sense/gravity.py`) and decimates to 50 Hz. Don't feed gravity-free data to the features or to ssl-wearables (it expects ~1 g).
- Tests use synthetic, seeded accelerometer windows from `backend/tests/synth.py` (50 Hz, in g, gravity on z). `tests/conftest.py` forces an in-memory DB, temp signing key and voice cache, and strips `ELEVENLABS_*` env vars — tests must never hit the real API or files.
- The demo patient is invented and flagged `illustrative` everywhere; keep that flag surfaced in any new view or export.
- Hindi/Kannada strings are machine-written and unreviewed; the PDF is English-only (fonts can't render Indic scripts).
- Saved doctor routes use a clinic key. Live routes also require a patient-approved link. Legacy patient data is accessible without identity verification. Use synthetic data on a trusted network.
- Untracked files in the repo root (a demo-plan spreadsheet, a PDF brief, a CSV export) are the user's working files. Don't commit or delete them.
