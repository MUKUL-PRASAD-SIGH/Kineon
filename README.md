# TremorTrack+ (Kineon)

A tremor-tracking platform for India, built for a hackathon. A smartwatch or phone motion sensor feeds a server that scores tremor, learns each patient's own baseline, and gives neurologists a signed report. It tracks and never diagnoses. The doctor makes every medical decision.

What sets it apart is that it says how sure it is and refuses to guess. A loose watch, a phone in a pocket, a walking arm or a brushing hand gets no score instead of a wrong one.

## Status

The privacy-first control plane supports illustrative Guardian sharing and hospital consultations. Its separate FastAPI deployment uses OIDC and a PostgreSQL metadata store. Clinical relay traffic is blocked pending cryptographic review. See [the control-plane guide](docs/control-plane.md).

The backend and doctor dashboard are built and tested. The Swift iPhone and Apple Watch app is in `ios/`, written against `contracts/openapi.json`. It needs a Mac with Xcode. On 1 Dec 2026 it was installed on an iPhone 17 and an Apple Watch SE 3, and watch windows reached the backend and were scored. Other features have not yet been checked one by one on a device.

| Area | State |
|---|---|
| Signal-quality gate, tremor score, confidence band | Built. Checked on synthetic signals and the PADS dataset. |
| Activity separation (voluntary movement vs tremor) | Built, with known limits (below). |
| Personal baseline | Built. Rolling median over the last 200 good windows. |
| Tremor model training | Capture mode, shared features, training-set builder and a Colab notebook comparing rules, XGBoost and ssl-wearables are built. No model has been trained on real recordings yet. The backend can load one with `KINEON_MODEL`; without it, scoring is the rules alone. See `Model_Training.md`. |
| Timeline, dose log, review queue | Built, on SQLite. |
| Calm Mode decision and outcome log | Built. Thresholds are untuned guesses. |
| Reports in English, Hindi and Kannada | Built. Hindi and Kannada text is machine-written and unreviewed. |
| PDF, CSV and PNG export with consent, audit log and signed digest | Built. |
| Calm voice (ElevenLabs) | Built, never called against the real API. Needs a key. |
| Doctor dashboard (React) | Saved patient files, two-sided live sharing, historical charts, and signed exports. |
| iPhone app (SwiftUI) | Runs on an iPhone 17; the watch-to-backend path works. Phone tremor test, watch upload queue, offline reading history, dose log, medical details, doctor access controls, SOS calling to emergency contacts and the regional emergency number, and required health details at sign-up. Patient/Guardian role screens and local patient-code linking have been added; those flows have not been individually device-tested. |
| Apple Watch app | Runs on an Apple Watch SE 3; its windows are scored by the backend. Sample rate, battery use and all-day recording not yet measured. Live motion at 50 Hz under a workout session, all-day recording, dose log, Calm screen. Relays through the phone. |
| Android app (Kotlin, Jetpack Compose) | Builds, passes its JVM tests and lint, and its API client passes live tests against the backend. Not yet run on a phone or emulator. Phone tremor test, live recording, offline history, upload queue, dose log, medical details, doctor live sharing, PDF/PNG export. No watch yet (Wear OS is planned). |
| History-aware alerts, personal movement baselines, guardian verdicts (backend, dashboard) | Built in the backend and dashboard. An alert needs 3 tremor windows within 120 s above the person's own level; a person's own recorded everyday movements are not counted as tremor; a guardian answers each alert at `/guardian` and the doctor sees the Alert log. Thresholds are untuned guesses. Guardians can also answer in the iPhone and Android apps (Guardian home, Tremor alerts), which check every 30 s while open and show a local notification; the Android screens build, the iPhone screens have not been compiled. Calibration and the exam have no app screen yet. See `docs/clinical-methods-and-pivot.md`. |
| Server sign-in and push (backend, dashboard, apps) | Built. Patient and guardian accounts with passwords (scrypt) and 30-day tokens; a patient invites a guardian with a one-time 8-character code. Alerts, calibration and the exam need the patient or a linked guardian. Server push (APNs/FCM) is written but **not used**: the team decided not to set up an Apple push key or a Firebase project. Guardians get alerts from the in-app check instead, which runs only while the app is open on the Guardian home (or the `/guardian` page is open). |
| Training data from public sets and alerts | Built: `scripts/import_pads.py` (PADS healthy controls as not tremor, optional weak patient tremor; start vibration trimmed, gravity rebuilt from the gyroscope, 50 Hz; tested in `docs/pads-evaluation.md`) and `scripts/export_alert_windows.py` (answered alerts). See `docs/public-datasets.md`. |
| Guided tremor exam (backend) | Built as `POST /v2/patients/{pid}/exam`: rest, posture, kinetic, loaded and tapping tasks give frequency, strength, estimated wrist displacement and constancy, for the clinician. No app screen yet. |
| Patient and Guardian roles (iOS, Android) | Built. Separate local demo accounts and role-specific sign-in/sign-up; accounts have no password. Both roles can stay signed in on one phone and switch roles. A guardian can add a patient with the six-digit code shown in the patient account and view that patient on the same phone. Role flows have not been individually device-tested. |
| SOS, emergency details and appearance (iOS, Android) | Built. SOS calls go through the system dialer; no alert or data is sent to emergency contacts. Health details and appearance controls are included. |
| Local demo authentication | Clinic key for saved files and a patient code for live sharing. Use synthetic data on a trusted network. |
| Control-plane authentication | OIDC access tokens and device credentials for relay connections. |

## Run the local demo

Needs Python 3.12 or newer with [uv](https://docs.astral.sh/uv/), and Node.

Backend, from `backend/`:

```
uv sync
uv run pytest
uv run python -m app.store.seed          # creates the illustrative 14-day demo patient
uv run uvicorn app.main:app --port 8000
```

Dashboard, from `dashboard/`, with the backend running:

```
npm install
npm run dev                               # http://localhost:5173, proxies dashboard API calls to port 8000
```

Open the dashboard and load `demo-patient`. The demo patient is invented and is labelled illustrative everywhere it appears.

iPhone and watch apps, on a Mac with Xcode and a toolchain that supports Swift tools version 6.4, from `ios/`:

```
(cd TremorKit && swift test)             # shared package, no Xcode project needed
cp Config/Local.xcconfig.example Config/Local.xcconfig   # set your team id and a unique bundle prefix, then open TremorTrack.xcodeproj
```

Android app, with JDK 17+ and the Android SDK (Android Studio sets both up), from `android/`:

```
./gradlew :core:test                      # shared module (contract check included), no emulator needed
./gradlew test assembleDebug lintDebug    # everything; the APK lands in app/build/outputs/apk/debug/
KINEON_LIVE_URL=http://localhost:8000 ./gradlew :core:test   # also runs LiveBackendTest; use a throwaway KINEON_DB
```

The same-phone Guardian demo has been exercised on Android hardware. The broader emulator and device checks are listed under "Android status and handover" in `KINEON_PLAN.md`.

### Android live phone readings

The networked Android build has a **Live phone readings** card on the Guardian home screen. On the private phone demo network, the server operator can enable it for one existing pairing with `KINEON_LIVE_PHONE_PATIENT_ID`, `KINEON_LIVE_PHONE_GUARDIAN_ID`, and `KINEON_LIVE_PHONE_DEVICE_HASH` (the SHA-256 digest of the patient device key). The foreground Guardian app checks the demo API for the latest scored live window every two seconds.

### Android on-device patient demo

The opt-in patient build runs the Rust NeuroSense quality checks and rule-based scorer on the phone for the 30-second test and live recording. It stores scored history locally. This build uses a separate app ID and does not upload recordings to the clinic demo API. Sign-in and the same-phone Guardian view remain local demo features.

Install Android NDK r28 or newer, set `ANDROID_NDK_HOME` to its directory, and install the Rust Android target. Run these commands from `android/` with an ARM64 phone connected:

```sh
rustup target add aarch64-linux-android
./gradlew -PkineonOnDeviceDemo=true :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
./gradlew -PkineonOnDeviceDemo=true :app:connectedDebugAndroidTest
```

Open **Kineon Patient Demo**, finish Patient setup, and start the 30-second test or a live recording. The rule-based scorer is illustrative. For the separately running OIDC control plane and relay, see the [control-plane guide](docs/control-plane.md).

Open `android/` in Android Studio to run it on a phone. On an emulator the app plays a synthetic signal and labels it "Simulated signal". From an emulator the laptop's backend is at `http://10.0.2.2:8000`; from a phone, use the laptop's LAN address with the backend started on `--host 0.0.0.0`.

`project.yml` is the source of the Xcode project: edit it and run `xcodegen`. For a phone to reach the backend, start it with `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` and enter the Mac's address in the app. Do this only on a trusted network or a personal hotspot with synthetic data. `TremorTrackPhoneOnly` is the same app without the watch, for installing before the watch is registered with your team.

### Share readings and medical details with a doctor

1. The watch sends motion windows to the paired iPhone. The phone saves them before uploading them for scoring, retries pending windows when connected, and keeps a copy of scored history and synced doses available offline.
2. In the dashboard, enter the patient ID and clinic key to open the saved medical record and historical tremor and dose charts. This works without a patient code.
3. To start a live feed, the doctor requests a six-digit code. The patient enters it under **Account → Live sharing with a doctor** and approves. The doctor selects **Start live sharing**.
4. The backend files the phone’s approved tremor scores and its medical details under the patient ID. Recent scores show in the live feed for up to two minutes and then appear in history. Ending live sharing moves the remaining approved scores into history and keeps the saved medical record available. An active link expires after 24 hours.

## Configuration

All optional. Set them before starting the backend.

| Variable | Default | Purpose |
|---|---|---|
| `KINEON_DB` | `kineon.sqlite3` | SQLite file. |
| `KINEON_CLINIC_KEY` | none | Shared clinic key for opening saved files and requesting live links. The illustrative demo works without it. |
| `KINEON_SIGNING_KEY` | `data/signing_key.pem` | Ed25519 key for signing exports. Created on first use with mode 0600. |
| `ELEVENLABS_API_KEY` | none | Needed to generate the calm voice. Without it the voice route returns 503. |
| `ELEVENLABS_VOICE_ID` | none | Default voice. `ELEVENLABS_VOICE_ID_KN`, `_HI` and `_EN` override it per language. |
| `ELEVENLABS_MODEL` | `eleven_v3` | The only ElevenLabs model whose language list includes Kannada. Check the id when you add a key. |
| `KINEON_VOICE_CACHE` | `data/voice_cache` | Generated audio. A hand-made `kn.mp3` here is served first, as a pre-recorded fallback for a demo. |
| `KINEON_MODEL` | none (rules only) | Path to a trained tremor model (`.onnx` with its `.meta.json`) exported by the Colab notebook. It decides tremor, not tremor or not sure for watch windows; see `GET /v2/model`. A missing or mismatched file falls back to the rules. |
| `KINEON_APNS_KEY_FILE`, `KINEON_APNS_KEY_ID`, `KINEON_APNS_TEAM_ID`, `KINEON_APNS_TOPIC`, `KINEON_APNS_SANDBOX` | none (off, not used) | Push to guardians' iPhones on a new alert. Not set up for this project. Needs a `.p8` key from the paid Apple Developer Program; the topic is the app's bundle id; `KINEON_APNS_SANDBOX=1` for development builds. |
| `KINEON_FCM_SERVICE_ACCOUNT` | none (off, not used) | Not set up for this project. Path to a Firebase service-account JSON file, for push to guardians' Android phones. |
| `KINEON_CAPTURE_DIR` | none (off) | Capture mode for training data. When set, every uploaded window is also saved raw to `<dir>/<date>.ndjson` with the label set through `POST /v2/capture/label`. Holds health data: keep it out of Git and use it only with consent. |

## The contract

`contracts/openapi.json` is generated from the FastAPI app and its Pydantic models in `backend/app/schemas.py`. The Swift app and the dashboard both build against it. The dashboard's TypeScript types are generated from it too.

After changing a route or schema:

```
cd backend && PYTHONPATH=. uv run python ../scripts/dump_openapi.py
cd ../dashboard && npm run gen
```

Routes: `POST /v1/windows` and `POST /v1/phone-test` (score a motion window), `GET /v1/patients/{id}/timeline` and `/baseline`, `POST /v1/patients/{id}/doses`, `GET /v1/review-queue` and `POST /v1/review-queue/{id}`, `POST /v1/patients/{id}/report`, `POST /v1/patients/{id}/consent` and `DELETE .../consent/{cid}`, `POST /v1/patients/{id}/export?format=pdf|csv|png`, `GET /v1/verify/{digest}`, `POST /v1/patients/{id}/calm/evaluate` and `/calm/outcome`, `GET /v1/calm/script?lang=en|hi|kn`.

Saved doctor routes use `X-Clinic-Key`. Live sharing uses `/v1/links` for approval and `GET /v1/doctor/patients/{id}/live` with the clinic key and approved bearer token. The phone uses `X-Patient-Device-Key` to associate its readings with the approved device.

Notes for the Swift side:
- A motion window carries accelerometer samples in g. The scorer needs at least 25 Hz and at least 5 seconds.
- A refused window comes back as `status: "insufficient_data"` with a `reason`. Show it as "not enough data" and never as a zero.
- `calm/evaluate` returns an `episode_id` when it triggers. Send it back to `calm/outcome`.
- When the voice route returns 503, fall back to haptic breathing alone.

## How the scoring works

`backend/app/sense/score.py` checks signal quality first, then splits the signal into frequencies. Tremor is a narrow, stable peak between 3 and 12 Hz. Voluntary movement spreads across the band and wanders, so those windows are withheld with the reason `voluntary_movement`. The score is the energy in the tremor band mapped to 0 to 100, with a confidence band from three sub-windows.

Exports are hashed with SHA-256 and signed with Ed25519. The digest comes back in the `X-Report-Digest` header. `GET /v1/verify/{digest}` says whether that exact file was issued, so any edit to a file fails the check. The dashboard hashes a chosen file in the browser, so the file is never uploaded to check it.

## Known limits

- **Scores are uncalibrated.** The 0 to 100 scale has not been compared with clinician ratings.
- **Activity separation has only seen PADS and synthetic data.** Thresholds came from PADS clinic tasks. A very regular voluntary rhythm, such as steady brushing, can pass as tremor. It needs retuning on real watch recordings. Walking, brushing, writing and eating are not named, because accelerometer data alone cannot name them reliably.
- **Calm Mode thresholds are guesses.** The outcome log is the data to tune them with.
- **The Hindi and Kannada text needs a native speaker** before it reaches a doctor.
- **The PDF is English only.** Its fonts cannot draw Indian scripts.
- **The iOS app is only partly checked on hardware.** It runs on one iPhone 17 and Apple Watch SE 3, and watch windows are scored end to end. The sample rate, battery use, all-day recording, offline queue and the SOS screen and patient/guardian role flows have not been checked on a device, and HealthKit under a free Apple ID is unconfirmed. SOS calls go through the dialer; it does not send alerts or share data with emergency contacts. The Swift package tests and the contract check need a Mac to run.
- **Guardians see alerts only while the app or page is open.** There is no server push (decided not to set up APNs or Firebase), so a guardian with the app closed is not told. For the demo, keep the guardian's phone on the Guardian home.
- **Server sign-in is new and basic.** No email verification, password reset or rate limiting; tokens sit in app preferences, not the Keychain/Keystore. Use it on a trusted network only.
- **The app's local sign-in is a demo.** Onboarding accounts are stored locally and have no password. Guardian patient-code links are checked only against patients on the same phone; the code is not a server-verified identity, and there is no backend guardian consent or audit flow. The phone keeps the original medical details. Live approval files a copy in the database. Hospital records require an external integration. Signed reports come from the dashboard.
- **The watch cannot run live all day.** All-day data comes from the watch's sensor recorder: no heart rate or gyroscope, and it arrives minutes late.
- **The doctor access flow is for demos.** Saved doctor endpoints use a shared clinic key. The original patient endpoints still allow legacy data access without identity verification. Use synthetic data until the service verifies patient and clinician identities and protects the patient API.
- **The Android app has not run on a device.** Budget phones may not deliver a steady 50 Hz; the phone test refuses recordings measured below 45 Hz (a provisional threshold). Queued readings retry only while the app is open (no background job yet), and there is no Wear OS app.
- **The signing key is an unencrypted file, and Ed25519 is not post-quantum.** Production needs a KMS or HSM and a post-quantum scheme.

## Commit messages (wHACKiest Commit)

Every commit in this repo uses the format `<prefix>: <short description>`, for example `whack: add guardian patient-code linking`. The prefix tells a reader at a glance what kind of change the commit is, so a commit holds one kind of change. Use exactly one of these nine:

| Prefix | Use it for | Example |
|---|---|---|
| `whack` | A new feature or capability | `whack: add QR share section to Summary` |
| `unbreak` | A bug fix: wrong behaviour made right | `unbreak: stop refused windows showing as zero` |
| `tune` | Same output, faster or lighter (performance) | `tune: cache the baseline median` |
| `blueprint` | Refactors, renames and moves, structure, lockfiles and generated files | `blueprint: move guardian screens to Guardian/` |
| `polish` | Frontend and visual work: UI, styles, icons, images, fonts | `polish: use the Kineon logo in the dashboard` |
| `brainwave` | ML and AI work: models, training, notebooks, evaluation | `brainwave: export ssl-wearables as one .onnx file` |
| `checkpoint` | Tests | `checkpoint: cover the 45 Hz refusal` |
| `experiment` | Prototypes and throwaway spikes (`experiments/`, `prototype/`, `poc/`, `sandbox/`) | `experiment: try sqrt weighting` |
| `scribble` | Documentation: README, docs, changelog, comments | `scribble: explain the export trust chain` |

Rules: the first line is at most 72 characters, the description is at least 3 characters with no trailing period, and a bare word such as `update`, `changes`, `wip`, `misc`, `stuff` or `fix` is not a description. Say what changed (`whack: add google login`), not `update auth files`. If a change mixes categories, for example a feature plus its tests plus a docs edit, make one commit per category rather than one big commit.

### Setup for everyone on the team

The commit tool classifies your staged changes, suggests a prefixed message, and checks the format on every `git commit`. It is planned in [`roadmap.md`](roadmap.md) and does not exist in this repo yet. **Once it lands, every teammate runs `./setup.sh` once in their clone** (it installs the git hooks and asks for an optional Gemini key; without a key it works with rules only). After that, `git commit` does the rest, and `whack doctor` checks that the setup is healthy. Until then, write the prefix by hand following the table above. Do not bypass the hooks with `--no-verify` except for the tool's own split commits. Never commit your API key; it lives in `~/.config/whackiest/env`.

`roadmap.md` is the build plan for the tool: 13 phases from the project setup to the `v0.1.0` release, and the nine categories' detection rules.

## README generator (brownie challenge, part 2)

Part 2 of the wHACKiest brownie challenge is a GitHub Action that writes and maintains a project-specific README. It lives in [`readme-action/`](readme-action/) and runs from [`.github/workflows/readme.yml`](.github/workflows/readme.yml) on every push to `main` and on manual dispatch. Part 1 is the commit tool above.

It reads the repository (and a problem statement if there is one), picks a category (AI/ML, fintech, web, developer tool, mobile or general), and adds sections for that category, for example Models, Datasets and Evaluation metrics for AI/ML, or Transaction workflow and Security considerations for fintech. It also lists languages, technologies, folders, scripts and environment variables. It never rewrites existing text: generated content sits between `<!-- whackiest-readme:start -->` and `<!-- whackiest-readme:end -->`, and a README with no markers keeps every line and gains one block after its intro. A second run with no repo changes does nothing.

**Set it up in this repo:** merge the workflow to `main`. Optionally add a `GEMINI_API_KEY` repository secret (Settings, Secrets and variables, Actions); it is only used to write a two-sentence summary for a repo that has no README yet, and only the detected facts are sent, never source code. If `main` is protected, the bot's push is blocked; allow it or run the generator by hand.

**Use it in another repo:** add `.github/workflows/readme.yml` with `permissions: {contents: write}`, a checkout step and `uses: V4RSH1TH-R3DDY/Kineon/readme-action@main` (the repo must be public, or in the same org). Pass `statement: path/to/problem.md` to point it at the hackathon problem statement.

**Try it locally:** `python3 readme-action/readme_gen.py --check` says whether the README is out of date; without `--check` it writes it. Tests: `backend/.venv/bin/python -m pytest readme-action/tests`. Limits: the category is a keyword guess, the type-specific sections are marked "Needs the team's input" rather than invented, and it cannot read PDFs.

## Data

Signal processing was checked against the [PADS Parkinson's Disease Smartwatch dataset](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/), which is licensed CC BY-NC-SA 4.0 (non-commercial). It is not in this repository. To reproduce the checks, download it into `backend/data/pads/` and run `scripts/eval_pads.py`. Do not ship models trained on it in a commercial product without checking its terms.

## Layout

```
backend/app/    FastAPI app: sense/ (scoring), twin/ (baseline), store/, trust/, report/, voice/, calm.py
backend/tests/  pytest suite
dashboard/      React doctor dashboard (Vite, TypeScript)
contracts/      openapi.json
scripts/        dump_openapi.py, eval_pads.py
ios/            Swift app: TremorKit (shared package), TremorTrack (iPhone), TremorTrackWatch
android/        Kotlin app: core (shared JVM module, like TremorKit), app (Jetpack Compose phone app)
docs/           video voiceover scripts, watch-feasibility.md
```
