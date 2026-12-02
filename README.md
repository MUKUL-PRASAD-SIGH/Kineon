<div align="center">

<img src="dashboard/public/logo.png" alt="Kineon logo" width="120"/>

# Kineon · TremorTrack+

**Tremor tracking from the wrist, for people with Parkinson's and the families and doctors around them.**
<br/>An Apple Watch or phone measures the hand's motion. Kineon scores tremor, tells it apart from everyday movement, alerts a guardian only when it matters, and gives the neurologist the raw evidence and a signed report.
<br/>**It tracks and never diagnoses.** When it is not sure, it says so instead of guessing.

<br/>

[![wHACKiest 2026](https://img.shields.io/badge/built%20for-wHACKiest%202026%20edition-ff3d7f?style=for-the-badge)](#team)
[![Tracks, never diagnoses](https://img.shields.io/badge/medical-tracks%2C%20never%20diagnoses-0b7285?style=for-the-badge)](#known-limits)

[![README Action](https://github.com/V4RSH1TH-R3DDY/Kineon/actions/workflows/readme.yml/badge.svg)](https://github.com/V4RSH1TH-R3DDY/Kineon/actions/workflows/readme.yml)
![Backend tests](https://img.shields.io/badge/backend%20tests-235%20passing-2ea44f)
![Commit tool tests](https://img.shields.io/badge/commit%20tool%20tests-806%20passing-2ea44f)
![Commits](https://img.shields.io/badge/commits-9%20wHACKiest%20prefixes-8250df)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![XGBoost](https://img.shields.io/badge/XGBoost-model%20gate-EB5B25)
![ONNX](https://img.shields.io/badge/ONNX-runtime-005CED?logo=onnx&logoColor=white)
![React](https://img.shields.io/badge/React-dashboard-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Swift](https://img.shields.io/badge/Swift-iPhone%20%2B%20Watch-F05138?logo=swift&logoColor=white)
![Kotlin](https://img.shields.io/badge/Kotlin-Android-7F52FF?logo=kotlin&logoColor=white)
![Rust](https://img.shields.io/badge/Rust-NeuroSense%20core-000000?logo=rust&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-control%20plane-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)

**Made for the wHACKiest 2026 edition by [Mukul Prasad](https://github.com/MUKUL-PRASAD-SIGH), [Varshith Reddy](https://github.com/V4RSH1TH-R3DDY), [Aniket Agarwal](https://github.com/aniketaggarwal) and [Arjit Shivshankar](https://github.com/Arjit-Dot).**

[The problem](#the-problem) · [What's different](#what-kineon-does-differently) · [Architecture](#how-everything-connects) · [Demo the whole flow](#demo-the-whole-flow) · [Run it](#run-it-locally) · [Status](#status) · [Brownie challenges](#wackiest-brownie-challenges) · [Limits](#known-limits) · [Team](#team)

</div>

---

## The problem

India has well over a million people with Parkinson's and very few movement-disorder specialists. A neurologist sees a patient for a few minutes every few months and has to judge medication from a short exam and the family's memory of "how the shaking has been". Between visits nobody measures anything.

Wrist trackers exist, but they have one well-known failure: **steady everyday movement looks like tremor.** Brushing teeth, stirring a pot, writing and rolling rotis all put a rhythmic 3–8 Hz signal on the wrist. A tracker that calls these tremor floods families with false alarms and gives doctors numbers they cannot trust.

## What Kineon does differently

| | Typical tracker | Kineon |
|---|---|---|
| **Bad signal** (loose watch, phone in pocket, too short) | Gives a number anyway | Refuses with a reason: "Not enough data", never a zero |
| **Brushing, stirring, writing** | Often scored as tremor | A trained XGBoost model checks every watch window: **brushing called tremor 0% of the time** on people it never saw (the rules alone: 64–80%) |
| **Unsure cases** | Forced yes or no | Three answers: tremor, not tremor, **not sure** |
| **Alerts** | Every spike | Two stages: a *concern* after about a minute, an *alert* only for a long, steady run above the person's **own** baseline |
| **Family** | No loop | A guardian answers each alert ("false positive, she was brushing"), and every answer becomes a real-life label |
| **Doctor** | A score on a chart | Daily summary, alert log with the guardian's answers, the **raw signal** of any reading, a visit summary, and an export **signed with Ed25519** that fails a check if anyone edits it |
| **Privacy** | Account by default | Consent-based doctor shares (chosen days, revocable), clinic key, audit log; a separate OIDC control plane for production-style sharing |

**How we chose the model:** a head-to-head Colab run on **2,534 real windows from 145 people** compared the rules, XGBoost and the ssl-wearables deep model. ssl-wearables found more tremor but called brushing, stirring and writing tremor, so XGBoost is deployed. On a new person's brushing it said "not tremor" in **5 of 5** windows, where the rules said tremor in 2. On real Parkinson's patients wearing a smartwatch it never saw ([Monipar](https://zenodo.org/records/8104853)): **0% false alarms at rest, 0–7% in healthy hand exercises (rules: 9–20%)**. The price of that strictness is honest too: it catches 20.5% of clearly visible tremor per 10-second reading at the deployed cutoff, and the alert logic builds on many readings, not one.

## How everything connects

Every interface talks to one FastAPI backend through one generated contract ([`contracts/openapi.json`](contracts/openapi.json)), so the iPhone, Android and web clients agree on every field.

```mermaid
flowchart LR
    subgraph PATIENT["Patient"]
        WATCH["Apple Watch app<br/>50 Hz motion under a workout session<br/>dose log, Calm screen"]
        IPHONE["iPhone app, Patient role<br/>phone test, live recording, Report,<br/>Model check, daily summary, SOS"]
        NS["NeuroSense, Rust<br/>on-phone scorer and model"]
        ANDROID["Android app<br/>Patient and Guardian roles"]
    end

    subgraph FAMILY["Guardian"]
        GAPP["Kineon Guardian iOS app<br/>and Guardian role in both apps"]
        GWEB["/guardian web page"]
    end

    subgraph DOCTOR["Doctor"]
        DASH["Doctor dashboard /<br/>patients, daily summary, alerts,<br/>timeline, review queue, export"]
        CLINIC["Kineon Clinic /clinic<br/>live file, raw signal,<br/>visit summary, zoomable trends"]
    end

    subgraph API["FastAPI backend"]
        GATE["Quality gate"] --> DSP["Welch spectrum<br/>tremor-band RMS"] --> MODEL["XGBoost model gate<br/>or rules"]
        MODEL --> PERS["Personal movement<br/>baseline"] --> HIST["History: concern, alert"]
        STORE[("SQLite store<br/>scores, doses, alerts,<br/>consents, audit log")]
        SIGN["Ed25519 signer<br/>SHA-256 digest"]
        OBS["Observability<br/>rolling metrics"]
    end

    WATCH -- "10 s windows over WatchConnectivity" --> IPHONE
    IPHONE -. "optional on-phone scoring" .-> NS
    IPHONE -- "HTTPS upload, Outbox retries" --> GATE
    ANDROID -- "HTTPS upload" --> GATE
    HIST --> STORE
    GAPP -- "polls live state every 30 s, answers alerts" --> HIST
    GWEB -- "verdicts" --> HIST
    DASH -- "consent share or clinic key" --> STORE
    CLINIC -- "readings every 5 s, raw signal" --> STORE
    DASH -- "signed PDF / CSV / PNG" --> SIGN
    OBSPAGE["/observability page"] --> OBS
```

How the model gets there, and the other pieces around the product:

```mermaid
flowchart LR
    REC["Team recordings on the watch<br/>labelled in /capture"] --> BUILD["build_training_set.py"]
    PADS["PADS dataset<br/>gravity rebuilt, 50 Hz"] --> BUILD
    BUILD --> COLAB["Colab notebook<br/>rules vs XGBoost vs ssl-wearables"]
    COLAB --> ONNX["xgb-fv2 .onnx<br/>loaded with KINEON_MODEL"]
    ONNX --> BACKEND["Backend model gate"]
    ONNX --> RUST["NeuroSense on the iPhone<br/>parity-tested against Python"]
    MONIPAR["Monipar patients"] --> EVAL["eval_monipar.py<br/>external test"]
    PADSR["PADS patients"] --> REPLAY["replay_pads.py / clinical replay<br/>real tremor for the demo"] --> BACKEND

    subgraph CP["Privacy-first control plane, separate deployment"]
        OIDC["OIDC sign-in"] --> CPAPI["Control-plane API"] --> PG[("PostgreSQL metadata")]
        CPAPI --> RELAY["Encrypted relay<br/>patient, guardian, hospital"]
    end
```

### What happens to one reading

```mermaid
sequenceDiagram
    autonumber
    participant W as Apple Watch
    participant P as iPhone
    participant B as Backend
    participant G as Guardian
    participant D as Doctor
    W->>P: 10 s of 50 Hz motion (WatchConnectivity)
    P->>B: upload window (saved first, retried if offline)
    B->>B: quality gate, then Welch spectrum and tremor-band RMS
    B->>B: model gate: tremor / not tremor / not sure
    B-->>P: score 0–100 with confidence band, or a refusal with a reason
    B->>B: 3 tremor-like windows in 60 s: concern (nobody called)
    B->>B: long steady run above own baseline: alert
    G->>B: polls live state, sees the alert
    G->>B: answers: tremor, or false positive with a note
    D->>B: opens the shared file: daily summary, alerts, raw signal
    D->>B: exports a signed report, verifies the digest later
```

## The interfaces

| Interface | Who uses it | Where | What it does |
|---|---|---|---|
| Apple Watch app | Patient | `ios/TremorTrackWatch/` | Records 50 Hz motion, logs doses, Calm breathing, Simulate page for people without a tremor (labelled simulated) |
| iPhone app, Patient | Patient | `ios/TremorTrack/Patient/` | Phone tremor test, live recording with spectrum Report, Model check card, daily summary, doses, medical details, doctor sharing, SOS, calm voice on the Tremor card |
| Kineon Guardian app, and the Guardian role | Family | `ios/KineonGuardian/`, `ios/TremorTrack/Guardian/` | Tremor alerts, answer each one, daily summary, emergency view |
| Android app | Patient and guardian | `android/` | Kotlin + Compose port: phone test, live recording, history, doses, sharing, guardian screens |
| Doctor dashboard | Neurologist | `dashboard/` at `/` | Doctor account, patient list, daily summary, alert log with guardian answers, timeline, review queue, signed export and verify |
| Kineon Clinic | Neurologist | `/clinic` | Live file (new readings every 5 s), raw signal of any reading, visit summary, before/after a dose change, zoomable trends |
| Guardian page | Family | `/guardian` | Answer alerts in a browser, with the clinical replay banner during a replay |
| Patient account | Patient | `/account` | Sign in, invite a guardian, give a doctor a consent code |
| Labeller | Team | `/capture` | Label training recordings live, see each window's model decision |
| Observability | Evaluators | `/observability` | Requests, errors, latency and active users in the last 60 s |
| Control plane | Production path | `backend/control_plane/` | OIDC, PostgreSQL, QR pairing, patient-approved hospital snapshots, encrypted relay |
| NeuroSense | iPhone, host | `core/neurosense/` | Rust port of features, rules and model, tested against the Python outputs |

## Demo the whole flow

About 15 minutes from a working watch to a signed report. The full spoken script is in the team's demo doc; these are the steps and commands.

**Before you start.** The trained models are not in Git. Unzip `kineon-models-20261201-1421.zip` (shared separately) into `backend/data/models/`, and download PADS into `backend/data/pads/` for the tremor replay. Use synthetic or consented data on a trusted network.

```bash
# Terminal 1: backend with the model, from backend/
uv sync
KINEON_CLINIC_KEY=demo-key \
KINEON_MODEL=data/models/xgb-fv2-20261201-1421.onnx \
KINEON_CLINICAL_REPLAY=1 \
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000

# Terminal 2: dashboard, from dashboard/
npm install && npm run dev        # http://localhost:5173
```

1. **It works, and it says which brain it is using.** Open `http://localhost:8000/v2/model`: it names `xgb-fv2-20261201-1421`. Put the watch on, start tracking on the watch, and point the iPhone at the laptop's address. Windows arrive every 10 seconds.
2. **Signal processing you can see.** On the iPhone, run a live recording and open its Report: the spectrum, the tremor-band RMS, the peak frequency and the score with its confidence band. Explain the pipeline: quality gate (at least 25 Hz and 5 s, no clipping, no flatline), detrend, Welch spectrum, tremor-band RMS mapped to 0–100.
3. **The model against the rules.** Brush your teeth with the watch on. The iPhone's **Model check** card shows each window: the model says *not tremor* with its probability, and the row shows what the rules alone would have said. Steady brushing is exactly what fools the rules.
4. **Real tremor, from a real patient.** Nobody on the team has a tremor, so play a PADS patient's recording through the same watch path:

   ```bash
   cd backend && PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy --every 3 --repeat 3
   ```

   Healthy rest first (nothing happens), then tremor: a *concern* after three tremor-like windows, then an *alert* once the run is long and steady. Or replay a Monipar patient with a clinician's grade beside each window: `scripts/play_clinical_case.py --email <patient> --password <pw>`.
5. **Calm, in their own language.** Start the backend with `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID`. On `/account` (patient) or `/guardian`, pick English, Hindi or Kannada and tick **Play automatically**: when the watch's tremor (or the watch's Simulate page) opens an emergency, the ElevenLabs breathing guide plays while the watch taps the rhythm. The iPhone plays it too after 3 tremor-like simulated readings in a minute, in the phone's language (Hindi or Kannada when the phone is set to one, else English), and its Tremor card shows **Calm voice playing** with Stop, or Play to start it by hand. The watch keeps tapping, because its speaker is not meant for longer speech. Only the fixed guide is sent to ElevenLabs, never patient data.
6. **The family closes the loop.** Open `/guardian` (or the Guardian app). The alert is there; answer it *False positive* or *Tremor*, with a note. The patient can also flag a false alarm. Every answer is a label for the next model.
7. **The doctor gets evidence, not just a number.** On the dashboard, create a doctor account. In `/account`, the patient creates a consent code (chosen days, optional medical record). The doctor enters it and opens the file: daily summary, the alert with the guardian's answer, timeline, review queue. Open `/clinic` for the live file and the **raw signal** of any reading. Export the raw windows for analysis:

   ```bash
   cd backend && PYTHONPATH=. uv run python ../scripts/export_windows.py --patient pads-replay --out /tmp/pads-export
   ```

8. **Trust.** Export a signed PDF from the dashboard, then verify it on the verify page: it passes. Change one byte and verify again: it fails. The digest is SHA-256, signed with Ed25519.
9. **How it was built.** `git log --oneline` shows every commit with a wHACKiest prefix, the README block below was written by the Action, and `/observability` shows the API's traffic live. See [the brownie challenges](#wackiest-brownie-challenges).

A seeded clinic patient with a dose change, for the `/clinic` view alone: run a second backend on port 8001 with its own `KINEON_DB`, then `scripts/seed_clinic_demo.py --url http://localhost:8001 --db <that db> --live`, and start the dashboard with `KINEON_API=http://localhost:8001 npm run dev`.

## Run it locally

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

`project.yml` is the source of the Xcode project: edit it and run `xcodegen`. For a phone to reach the backend, start it with `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` and enter the Mac's address in the app. Do this only on a trusted network or a personal hotspot with synthetic data. `TremorTrackPhoneOnly` is the same app without the watch, for installing before the watch is registered with your team.

Android app, with JDK 17+ and the Android SDK (Android Studio sets both up), from `android/`:

```
./gradlew :core:test                      # shared module (contract check included), no emulator needed
./gradlew test assembleDebug lintDebug    # everything; the APK lands in app/build/outputs/apk/debug/
KINEON_LIVE_URL=http://localhost:8000 ./gradlew :core:test   # also runs LiveBackendTest; use a throwaway KINEON_DB
```

Open `android/` in Android Studio to run it on a phone. On an emulator the app plays a synthetic signal and labels it "Simulated signal". From an emulator the laptop's backend is at `http://10.0.2.2:8000`; from a phone, use the laptop's LAN address with the backend started on `--host 0.0.0.0`. The same-phone Guardian demo has been exercised on Android hardware. The broader emulator and device checks are listed under "Android status and handover" in `KINEON_PLAN.md`.

<details>
<summary><b>Android live phone readings and the on-device patient demo</b></summary>

For server setup and pairing steps, see the [FastAPI phone setup guide](docs/fastapi-phone-setup.md). For iPhone Patient parity and sharing in both directions, see the [iOS and Android interoperability plan](docs/ios-patient-and-cross-platform-guardian-plan.md).

The networked Android build has a **Live phone readings** card on the Guardian home screen. On the private phone demo network, the server operator can enable it for one existing pairing with `KINEON_LIVE_PHONE_PATIENT_ID`, `KINEON_LIVE_PHONE_GUARDIAN_ID`, and `KINEON_LIVE_PHONE_DEVICE_HASH` (the SHA-256 digest of the patient device key). The foreground Guardian app checks the demo API for the latest scored live window every two seconds.

The opt-in patient build runs the Rust NeuroSense quality checks and rule-based scorer on the phone for the 30-second test and live recording. It stores scored history locally. This build uses a separate app ID and does not upload recordings to the clinic demo API. Sign-in and the same-phone Guardian view remain local demo features.

Install Android NDK r28 or newer, set `ANDROID_NDK_HOME` to its directory, and install the Rust Android target. Run these commands from `android/` with an ARM64 phone connected:

```sh
rustup target add aarch64-linux-android
./gradlew -PkineonOnDeviceDemo=true :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
./gradlew -PkineonOnDeviceDemo=true :app:connectedDebugAndroidTest
```

Open **Kineon Patient Demo**, finish Patient setup, and start the 30-second test or a live recording. The rule-based scorer is illustrative. For the separately running OIDC control plane and relay, see the [control-plane guide](docs/control-plane.md).

</details>

<details>
<summary><b>Share readings and medical details with a doctor (live link)</b></summary>

1. The watch sends motion windows to the paired iPhone. The phone saves them before uploading them for scoring, retries pending windows when connected, and keeps a copy of scored history and synced doses available offline.
2. In the dashboard, enter the patient ID and clinic key to open the saved medical record and historical tremor and dose charts. This works without a patient code.
3. To start a live feed, the doctor requests a six-digit code. The patient enters it under **Account → Live sharing with a doctor** and approves. The doctor selects **Start live sharing**.
4. The backend files the phone’s approved tremor scores and its medical details under the patient ID. Recent scores show in the live feed for up to two minutes and then appear in history. Ending live sharing moves the remaining approved scores into history and keeps the saved medical record available. An active link expires after 24 hours.

</details>

### Tests

| Part | Command | Result |
|---|---|---|
| Backend | `cd backend && uv run pytest` | 235 passed (2 Dec 2026) |
| wHACKiest commit tool | `cd whackiest-commit && .venv/bin/pytest` (Linux, WSL or macOS) | 806 passed (2 Dec 2026, WSL) |
| README Action | `uv run --no-project --with pytest python -m pytest readme-action/tests` | 7 passed (2 Dec 2026) |
| NeuroSense (Rust) | `cd core/neurosense && cargo test --offline` | Parity with the Python scorer and model |
| TremorKit (Swift) | `cd ios/TremorKit && swift test` | Needs a Mac |
| Android | `cd android && ./gradlew test` | JVM tests and the contract check |

## Status

The privacy-first control plane supports illustrative Guardian sharing and hospital consultations. Its separate FastAPI deployment uses OIDC and a PostgreSQL metadata store. Clinical relay traffic is blocked pending cryptographic review. See [the control-plane guide](docs/control-plane.md).

The backend and doctor dashboard are built and tested. The Swift iPhone and Apple Watch app is in `ios/`, written against `contracts/openapi.json`. It needs a Mac with Xcode. On 1 Dec 2026 it was installed on an iPhone 17 and an Apple Watch SE 3, and watch windows reached the backend and were scored. Other features have not yet been checked one by one on a device.

| Area | State |
|---|---|
| Signal-quality gate, tremor score, confidence band | Built. Checked on synthetic signals and the PADS dataset. |
| Activity separation (voluntary movement vs tremor) | Built, with known limits (below). |
| Personal baseline | Built. Rolling median over the last 200 good windows. |
| Tremor model training | Capture mode, shared features, training-set builder and a Colab notebook comparing rules, XGBoost and ssl-wearables are built. First real-data model (1 Dec 2026): `xgb-fv2-20261201-1421`, trained on PADS plus two team members' everyday activities, loaded with `KINEON_MODEL`; on a new person's brushing it answered not tremor in 5 of 5 windows (the rules: tremor in 2). It does not call imitated tremor tremor, so the tremor demo replays real PADS patients (`scripts/replay_pads.py`). The notebook picked ssl-wearables, but it called brushing, stirring and writing tremor on held-out team people, so XGBoost is deployed. The labeller page and the iPhone's **Model check** card show each window's model answer and probability (`GET /v2/model/recent`, in memory, latest 50 per patient id). Without a model, scoring is the rules alone. See `Model_Training.md` and `docs/pads-evaluation.md`. |
| Timeline, dose log, review queue | Built, on SQLite. |
| Calm Mode decision and outcome log | Built. Thresholds are untuned guesses. |
| Reports in English, Hindi and Kannada | Built. Hindi and Kannada text is machine-written and unreviewed. |
| PDF, CSV and PNG export with consent, audit log and signed digest | Built. |
| Calm voice (ElevenLabs) | Built: `GET /v1/calm/script?lang=en\|hi\|kn`, generated once and cached in `backend/data/voice_cache/`. The dashboard's `/account` and `/guardian` pages play it by hand or automatically when an emergency opens, simulated ones included (checked in a browser with a stand-in sound). The iPhone plays it after 3 tremor-like Simulate-page readings in 60 s, at most once in 5 minutes, with Play and Stop on the Tremor card; these iPhone changes have not been compiled. Never called against the real ElevenLabs API yet. Needs `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID`, set only in the backend's environment. |
| Doctor dashboard (React) | Saved patient files, two-sided live sharing, historical charts, and signed exports. |
| Kineon Clinic dashboard (`/clinic`) | Built. Live file with new readings every 5 s, visit summary (tremor share of judged time, by hour, after doses, before and after a change date, findings and caveats), zoomable trends, the raw signal of any reading, and signed exports (one-page PDF, interactive HTML, daily CSV). |
| iPhone app (SwiftUI) | Runs on an iPhone 17; the watch-to-backend path works. Phone tremor test, watch upload queue, offline reading history, dose log, medical details, doctor access controls, SOS calling to emergency contacts and the regional emergency number, and required health details at sign-up. Patient/Guardian role screens and local patient-code linking have been added; those flows have not been individually device-tested. |
| Apple Watch app | Runs on an Apple Watch SE 3; its windows are scored by the backend. Sample rate, battery use and all-day recording not yet measured. Live motion at 50 Hz under a workout session, all-day recording, dose log, Calm screen. Relays through the phone. |
| Android app (Kotlin, Jetpack Compose) | Builds, passes its JVM tests and lint, and works as the guardian for an iPhone patient: after the server sign-in and the patient's invite code, the guardian home's **Live from the watch** card polls `GET /v2/patients/{pid}/live` every 5 s and shows the watch's newest reading with the model's answer, a SIMULATED badge for the watch's Simulate page, and an open emergency with location, a call button and the guardian's answer, plus a notification once per emergency and per all clear (a live test runs this relay against a real backend; the screen itself has not run on a phone). Its API client passes live tests against the backend. Not yet run on a phone or emulator. Phone tremor test, live recording, offline history, upload queue, dose log, medical details, doctor live sharing, PDF/PNG export. No watch yet (Wear OS is planned). |
| History-aware alerts, personal movement baselines, guardian verdicts (backend, dashboard) | Built in the backend and dashboard. Two stages: about a minute of tremor-like readings shows a concern (nobody is called), and an alert opens only for a long, steady run (about 3–4 minutes of continuous tremor in a 5-minute window, steady frequency) or for tremor that keeps coming back (3 separate bouts in 15 minutes with one rhythm), above the person's own level; a person's own recorded everyday movements are not counted as tremor; a guardian answers each alert at `/guardian` and the doctor sees the Alert log. Thresholds are untuned guesses. Guardians can also answer in the iPhone and Android apps (Guardian home, Tremor alerts), which check every 30 s while open and show a local notification; the Android screens build, the iPhone screens have not been compiled. Calibration and the exam have no app screen yet. See `docs/clinical-methods-and-pivot.md`. |
| Server sign-in and push (backend, dashboard, apps) | Built. Patient and guardian accounts with passwords (scrypt) and 30-day tokens; a patient invites a guardian with a one-time 8-character code. Alerts, calibration and the exam need the patient or a linked guardian. Server push (APNs/FCM) is written but **not used**: the team decided not to set up an Apple push key or a Firebase project. Guardians get alerts from the in-app check instead, which runs only while the app is open on the Guardian home (or the `/guardian` page is open). |
| Training data from public sets and alerts | Built: `scripts/import_pads.py` (PADS healthy controls as not tremor, optional weak patient tremor; start vibration trimmed, gravity rebuilt from the gyroscope, 50 Hz; tested in `docs/pads-evaluation.md`) and `scripts/export_alert_windows.py` (answered alerts). See `docs/public-datasets.md`. |
| Daily tremor summary (backend, iPhone, Android, dashboard) | Built. `GET /v2/patients/{pid}/daily` (patient or guardian) and `/v2/doctor/patients/{pid}/daily` (clinic key): per local day the time worn, minutes of confirmed tremor and of "not sure" (shown apart), share of worn time, typical frequency, strength, worst hour, minutes per hour, bouts and alerts. Shown in the iPhone and Android Tremor tab and guardian home (needs the server sign-in) and as a table on the doctor dashboard. Android builds; the iPhone screen has not been compiled. |
| Clinical replay for the demo (backend) | Built. A real patient's recorded smartwatch data plays through the same path as a watch upload (scoring, model, history, concern, alert, guardian, daily summary): `POST /v2/patients/{pid}/clinical-replay`, status `GET`, stop `DELETE`, list `GET /v2/clinical-cases`. Off unless `KINEON_CLINICAL_REPLAY=1`. Two cases cut from Monipar (CC BY 4.0) by `scripts/make_clinical_cases.py`: patient SUPERVISED_4 week 6 (clinician-graded mild rest tremor) and a healthy control doing the same exam. With the 0.8 cutoff model the patient raises a concern at 20 s and an alert at 170 s, and the control raises nothing; with the strict 0.995 cutoff the patient gets a concern only. `scripts/play_clinical_case.py` runs it and prints the clinician's grade beside Kineon's state. While a replay's readings show, a "Clinical replay" banner (the status `label`, the case, the clinician's grade for the current window and the source) sits on the guardian alert card and the daily summary on iPhone and Android and on the dashboard's guardian page, and they refresh every 3-5 s during a replay. Android builds; the iPhone banner has not been compiled. |
| Doctor accounts and consent sharing (backend, dashboard, iPhone, Android) | Built. A doctor creates an account on the dashboard start page (with their name and clinic). The patient consents in their app (Account, Share with a doctor) or at `/account`: they choose 1 week to 1 year and whether to include the medical record, agree to the consent text, and get a one-time code (24 h) for the doctor. The doctor enters it under Your patients and sees a list (state now, open alerts, last reading, tremor today, guardians, share end) and each patient's file: daily summary, alerts with the guardian's answers and notes, who the guardians are, timeline, review queue and signed export. The patient sees and stops each share; guardians see which doctor gets their answers. Routes: `POST /v2/patients/{pid}/doctor-invites`, `GET`/`DELETE /v2/patients/{pid}/doctors`, `POST /v2/doctor/links`, `GET /v2/doctor/patients`, and `/v2/doctor/patients/{pid}/...` (clinic key or a doctor with a share in force). Link, revoke and export are in the audit log. `shortcut:` doctor accounts are not checked against a medical register. Dashboard checked in a browser; Android builds; the iPhone screens have not been compiled. |
| Guided tremor exam (backend) | Built as `POST /v2/patients/{pid}/exam`: rest, posture, kinetic, loaded and tapping tasks give frequency, strength, estimated wrist displacement and constancy, for the clinician. No app screen yet. |
| Patient and Guardian roles (iOS, Android) | Built. Separate local demo accounts and role-specific sign-in/sign-up; accounts have no password. Both roles can stay signed in on one phone and switch roles. A guardian can add a patient with the six-digit code shown in the patient account and view that patient on the same phone. Role flows have not been individually device-tested. |
| SOS, emergency details and appearance (iOS, Android) | Built. SOS calls go through the system dialer; no alert or data is sent to emergency contacts. Health details and appearance controls are included. |
| Observability (Brownie 3) | Built. `/observability` shows requests, errors, latency and active users from the last 60 s, behind its own key. |
| Local demo authentication | Clinic key for saved files and a patient code for live sharing. Use synthetic data on a trusted network. |
| Control-plane authentication | OIDC access tokens and device credentials for relay connections. |

## Configuration

All optional. Set them before starting the backend.

| Variable | Default | Purpose |
|---|---|---|
| `KINEON_DB` | `kineon.sqlite3` | SQLite file. |
| `KINEON_CLINIC_KEY` | none | Shared clinic key for opening saved files and requesting live links. The illustrative demo works without it. |
| `KINEON_SIGNING_KEY` | `data/signing_key.pem` | Ed25519 key for signing exports. Created on first use with mode 0600. |
| `KINEON_MODEL` | none (rules only) | Path to a trained tremor model (`.onnx` with its `.meta.json`) exported by the Colab notebook. It decides tremor, not tremor or not sure for watch windows; see `GET /v2/model`, and `GET /v2/model/recent?patient_id=` for the latest windows' decisions. A missing or mismatched file falls back to the rules. |
| `KINEON_CAPTURE_DIR` | none (off) | Capture mode for training data. When set, every uploaded window is also saved raw to `<dir>/<date>.ndjson` with the label set through `POST /v2/capture/label`. Holds health data: keep it out of Git and use it only with consent. |
| `KINEON_CLINICAL_REPLAY` | none (off) | `1` allows clinical replay: a real patient's recording from a public dataset played into a patient id as watch windows. It writes into that patient's history, so use it for a demo patient on a demo server only. Each replay is in the audit log. |
| `KINEON_CLINICAL_CASES` | `data/clinical_cases` | Folder of replay cases made by `scripts/make_clinical_cases.py` (outside Git). |
| `KINEON_OBSERVABILITY_KEY` | none | Access key for the `/observability` page (Brownie 3). Share it separately from the dashboard URL. |
| `ELEVENLABS_API_KEY` | none | Needed to generate the calm voice. Without it the voice route returns 503. |
| `ELEVENLABS_VOICE_ID` | none | Default voice. `ELEVENLABS_VOICE_ID_KN`, `_HI` and `_EN` override it per language. |
| `ELEVENLABS_MODEL` | `eleven_v3` | The only ElevenLabs model whose language list includes Kannada. Check the id when you add a key. |
| `KINEON_VOICE_CACHE` | `data/voice_cache` | Generated audio. A hand-made `kn.mp3` here is served first, as a pre-recorded fallback for a demo. |
| `KINEON_APNS_KEY_FILE`, `KINEON_APNS_KEY_ID`, `KINEON_APNS_TEAM_ID`, `KINEON_APNS_TOPIC`, `KINEON_APNS_SANDBOX` | none (off, not used) | Push to guardians' iPhones on a new alert. Not set up for this project. Needs a `.p8` key from the paid Apple Developer Program; the topic is the app's bundle id; `KINEON_APNS_SANDBOX=1` for development builds. |
| `KINEON_FCM_SERVICE_ACCOUNT` | none (off, not used) | Not set up for this project. Path to a Firebase service-account JSON file, for push to guardians' Android phones. |

**Keys go in `backend/.env`,** which Git ignores: copy `backend/.env.example` and fill in `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID`. Never commit it or paste the key in a chat. Load it when starting the backend, from `backend/`:

```bash
# Git Bash or WSL
set -a; . <(tr -d '
' < .env); set +a; uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```powershell
# PowerShell
Get-Content .env | Where-Object { $_ -match '^[A-Z_]+=.' } | ForEach-Object { $k, $v = $_ -split '=', 2; Set-Item "env:$k" $v }; uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The control plane has its own `CONTROL_*` settings: see the [control-plane guide](docs/control-plane.md).

## How the scoring works

`backend/app/sense/score.py` checks signal quality first: at least 25 Hz and 5 seconds, no clipping above 7.5 g on more than 2% of samples, no flatline, no high-frequency artefact. It then detrends the signal and computes a Welch spectrum (2-second segments, the three axes summed). Tremor is a narrow, stable peak between 3 and 12 Hz. Voluntary movement spreads across the band and wanders, so those windows are withheld with the reason `voluntary_movement`. The score is the RMS energy in the tremor band mapped to 0 to 100, with a confidence band from three sub-windows.

When `KINEON_MODEL` is set, `app/sense/model_gate.py` adds the trained XGBoost model for watch windows, after the quality checks. It reads 15 features from `app/sense/features.py` (the one extractor used for both training and live inference) and answers tremor at probability ≥ 0.995, not tremor at ≤ 0.99, and *not sure* in between. It never overrides a quality refusal and falls back to the rules if the model fails to load. Then `app/sense/personal.py` withholds a window that matches the person's own recorded everyday movement, and `app/sense/history.py` decides concern and alert.

Exports are hashed with SHA-256 and signed with Ed25519. The digest comes back in the `X-Report-Digest` header. `GET /v1/verify/{digest}` says whether that exact file was issued, so any edit to a file fails the check. The dashboard hashes a chosen file in the browser, so the file is never uploaded to check it.

## The contract

`contracts/openapi.json` is generated from the FastAPI app and its Pydantic models in `backend/app/schemas.py`. The Swift app, the Android app and the dashboard all build against it, and the dashboard's TypeScript types are generated from it. Contract tests in Swift and Kotlin compare every model's wire keys with it.

After changing a route or schema:

```
cd backend && PYTHONPATH=. uv run python ../scripts/dump_openapi.py
cd ../dashboard && npm run gen
```

Routes: `POST /v1/windows` and `POST /v1/phone-test` (score a motion window), `GET /v1/patients/{id}/timeline` and `/baseline`, `POST /v1/patients/{id}/doses`, `GET /v1/review-queue` and `POST /v1/review-queue/{id}`, `POST /v1/patients/{id}/report`, `POST /v1/patients/{id}/consent` and `DELETE .../consent/{cid}`, `POST /v1/patients/{id}/export?format=pdf|csv|png`, `GET /v1/verify/{digest}`, `POST /v1/patients/{id}/calm/evaluate` and `/calm/outcome`, `GET /v1/calm/script?lang=en|hi|kn`. The `/v2` routes cover sign-in, alerts, verdicts, the daily summary, doctor shares, the clinic file, the model, capture, clinical replay and observability.

Saved doctor routes use `X-Clinic-Key`. Live sharing uses `/v1/links` for approval and `GET /v1/doctor/patients/{id}/live` with the clinic key and approved bearer token. The phone uses `X-Patient-Device-Key` to associate its readings with the approved device.

Notes for app developers:
- A motion window carries accelerometer samples in g. The scorer needs at least 25 Hz and at least 5 seconds.
- A refused window comes back as `status: "insufficient_data"` with a `reason`. Show it as "not enough data" and never as a zero.
- `calm/evaluate` returns an `episode_id` when it triggers. Send it back to `calm/outcome`.
- When the voice route returns 503, fall back to haptic breathing alone.

## How to use the API

The backend serves interactive docs at `http://localhost:8000/docs` (Swagger) and the full schema at `contracts/openapi.json`. The examples below use `curl` against a local backend (`uv run uvicorn app.main:app --port 8000`). Use synthetic data and a trusted network.

**Who can call what**

| Caller | Credential | Used for |
|---|---|---|
| Phone or watch | none, or `X-Patient-Device-Key` (32-128 chars) after a live link is approved | upload windows, read own timeline, log doses |
| Patient, guardian, doctor | `Authorization: Bearer <token>` from `/v2/auth/login` (30 days) | `/v2/...` routes for their role |
| Clinic | `X-Clinic-Key: <KINEON_CLINIC_KEY>` | saved doctor routes under `/v1/doctor/...` |
| Operator | `X-Observability-Key: <KINEON_OBSERVABILITY_KEY>` | `GET /v2/observability/snapshot` |

**1. Score a motion window** (accelerometer in g; at least 25 Hz and 5 s, so 250 samples at 50 Hz)

```
python3 - <<'PY' > window.json
import json, math
n, hz = 250, 50
accel = [[0.0, 0.0, 1.0 + 0.2 * math.sin(2 * math.pi * 5 * i / hz)] for i in range(n)]   # a 5 Hz wobble on gravity
print(json.dumps({"patient_id": "my-patient", "started_at": "2026-12-02T09:00:00Z", "sample_rate_hz": hz, "accel": accel, "source": "watch"}))
PY
curl -s -X POST localhost:8000/v1/windows -H 'content-type: application/json' -d @window.json
```

The reply has `status` (`ok` or `insufficient_data`), `tremor_score` (0-100), `band_low`/`band_high`, `dominant_hz`, `activity` and, when refused, a `reason`. Show a refusal as "not enough data", never as zero. `POST /v1/phone-test` takes the same body for the 30-second phone test.

**2. Read history, baseline and log a dose**

```
curl -s localhost:8000/v1/patients/my-patient/timeline
curl -s localhost:8000/v1/patients/my-patient/baseline
curl -s -X POST localhost:8000/v1/patients/my-patient/doses -H 'content-type: application/json' \
  -d '{"taken_at": "2026-12-02T08:00:00Z", "label": "Levodopa 100 mg", "tags": ["sleep_poor"]}'
```

Try `demo-patient` (after `uv run python -m app.store.seed`) to see a full 14-day history.

**3. Create an account and sign in** (roles: `patient`, `guardian`, `doctor`)

```
curl -s -X POST localhost:8000/v2/auth/register -H 'content-type: application/json' \
  -d '{"email": "dr@example.com", "password": "at-least-8-chars", "role": "doctor", "display_name": "Dr A. Rao, City Clinic"}'
TOKEN=$(curl -s -X POST localhost:8000/v2/auth/login -H 'content-type: application/json' \
  -d '{"email": "dr@example.com", "password": "at-least-8-chars"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')
curl -s localhost:8000/v2/auth/me -H "Authorization: Bearer $TOKEN"
```

A patient account also needs `"patient_id"`, the ID the phone uploads with. The token is shown once; send it as `Authorization: Bearer ...` afterwards.

**4. Share with a doctor, invite a guardian**

```
# patient: make a one-time share code for the doctor
curl -s -X POST localhost:8000/v2/patients/my-patient/doctor-invites -H "Authorization: Bearer $PATIENT_TOKEN" \
  -H 'content-type: application/json' -d '{"access_days": 30, "share_record": false}'
# doctor: add the patient with that code, then list and read
curl -s -X POST localhost:8000/v2/doctor/links -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' -d '{"code": "ABCD-2345"}'
curl -s localhost:8000/v2/doctor/patients -H "Authorization: Bearer $TOKEN"
curl -s localhost:8000/v2/doctor/patients/my-patient/daily -H "Authorization: Bearer $TOKEN"
```

Check the exact invite fields in `/docs`. Guardians use `POST /v2/patients/{pid}/guardian-invites` (patient) and `POST /v2/guardian/links` (guardian), then `GET /v2/patients/{pid}/live` and `/alerts`, and answer with `POST /v2/alerts/{id}/verdict`.

**5. Reports, exports and verification** (saved doctor routes with the clinic key)

```
curl -s -X POST 'localhost:8000/v1/doctor/patients/demo-patient/export?format=pdf' -H "X-Clinic-Key: $KINEON_CLINIC_KEY" \
  -D headers.txt -o report.pdf
grep -i x-report-digest headers.txt
curl -s localhost:8000/v1/verify/<digest>          # says whether that exact file was issued and signed
```

`format` is `pdf`, `csv` or `png`. The patient-side `POST /v1/patients/{id}/export` takes a body `{"consent_id": "..."}` from `POST /v1/patients/{id}/consent`.

**6. Live sharing with a six-digit code** (clinic key): `POST /v1/links` (doctor asks), the patient approves in the app with `POST /v1/links/approve`, the doctor confirms with `POST /v1/links/{id}/confirm`, then reads `GET /v1/doctor/patients/{id}/live`.

**7. Operations and the model**

```
curl -s localhost:8000/v2/model                                    # which model is loaded, or rules only
curl -s localhost:8000/v2/observability/snapshot -H "X-Observability-Key: $KINEON_OBSERVABILITY_KEY"
```

Errors come back as JSON `{"detail": "..."}` with the usual codes: 401 bad or missing credential, 403 not allowed (for example no active share), 404 unknown patient, 409 already exists, 422 invalid body, 501 route not built yet. After changing a route or schema, regenerate the contract as described above.

## wHACKiest brownie challenges

| Part | Where | Status |
|---|---|---|
| 1. Commit classification and messages | [`whackiest-commit/`](whackiest-commit/), installed by [`whackiest-commit/setup.sh`](whackiest-commit/setup.sh) | Built: the git hooks classify staged changes into the nine prefixes, suggest a message, let the developer review it, split mixed changes and validate the format. 806 tests pass; 66% exact-prefix accuracy on 68 labelled commits of this repo, rules only. |
| 2. README generator Action | [`readme-action/`](readme-action/), run by [`.github/workflows/readme.yml`](.github/workflows/readme.yml) | Built and running on `main`. The [generated block](#auto-generated-project-facts) in this README is its output, committed by `whackiest-readme[bot]`. |
| 3. Observability | [`backend/app/observability.py`](backend/app/observability.py), [`dashboard/src/Observability.tsx`](dashboard/src/Observability.tsx) | Built: a live page of the API's requests, errors, latency and active users. |

```mermaid
flowchart LR
    DEV["git commit"] --> HOOK["Part 1: pre-commit hook<br/>classify, suggest, review, split"]
    HOOK --> MSGCHK["commit-msg hook<br/>validates the prefix"]
    MSGCHK --> PUSH["push to main"]
    PUSH --> ACTION["Part 2: README Action<br/>rewrites only its marked block"]
    ACTION --> BOT["scribble: refresh generated README sections"]
    API2["Running API"] --> METRICS["Part 3: rolling metrics"] --> PAGE["/observability"]
```

### Part 1: commit messages (wHACKiest Commit)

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

**Setup, once per clone.** The commit tool reads what you staged, picks the prefix, writes the message, lets you review it in the terminal, and splits commits that mix several kinds of change. Every teammate runs one command, once, in their clone:

```bash
./whackiest-commit/setup.sh
```

What it does (it is safe to run again):

1. Checks git and Python 3.10+, installs the tool with `pre-commit` and `prompt_toolkit` into `~/.local/share/whackiest/venv` and links the `whack` commands into `~/.local/bin`.
2. Asks for an optional Gemini API key (input hidden). Press **Enter to skip**: the tool then works fully offline with rules. A key is verified and stored in `~/.config/whackiest/env` with mode 600, never in the repository.
3. Installs the git hooks through the committed [`.pre-commit-config.yaml`](.pre-commit-config.yaml) and points this clone's `core.editor` at the `whack-editor` shim (your own editor is kept as the fallback).
4. Runs `whack doctor --offline` and prints anything that needs fixing.

Then commit as usual, from a terminal:

```bash
git add -A
git commit            # review the suggested message: [Enter] accept, [e]dit, [r]egenerate, [p]refix, [q]uit
```

- **Mixed changes** (for example a feature, its tests and a docs edit) open a menu: `[s]plit` makes one commit per category on a new `split/...` branch (pushed, except from a protected branch such as `main`), `[o]ne commit` keeps them together, `[a]bort` changes nothing. `whack undo-split` takes a split back.
- `git commit -m "<prefix>: ..."` skips the review but the message is still validated. Merges, rebases, amends and `fixup!` commits are left alone. `WHACKIEST_SKIP=1` bypasses the hooks once; do not use `--no-verify`.
- `whack doctor` checks the setup and says how to fix each problem; `whack uninstall` removes the hooks and restores your editor. **On Windows use WSL or Git Bash**, from a terminal (not an IDE commit button), and type the review keys at normal speed.

**How to show it, in 3 minutes:**

1. **Its commits:** `git log --format='%h %s' -20` on `main`: every message has a prefix, and many were written and split by the tool. Compare with the history before it (`feat(...)`, `docs:`).
2. **One kind of change:** add a new `src/login.py`, `git add`, `git commit`. The screen shows `DOMINANT: whack 100%`, the reason per file, and the suggestion `whack: add login`. Press Enter.
3. **Edit before committing:** change a doc, `git commit`, press `e`, change the wording, Enter.
4. **Mixed changes:** stage a source file, a test and a doc edit together, `git commit`. The menu shows the share of each kind. Press `s`, then `git log --oneline -3`: three commits in dependency order (whack, checkpoint, scribble).
5. **Bad messages are blocked:** `git commit -m "update"` is rejected with the nine prefixes and an example.
6. **How good it is:** `cd whackiest-commit && .venv/bin/whack replay .. --labels eval/labels.csv` replays 68 hand-labelled commits of this repo and prints the accuracy, the confusion matrix and every miss (the classifier never sees the original message). With no key or network, every suggestion is labelled `(rules)`.

Full documentation: [`whackiest-commit/README.md`](whackiest-commit/README.md). Build plan: [`roadmap.md`](roadmap.md). Scoring design: [`whackiest-commit/docs/design.md`](whackiest-commit/docs/design.md). Accuracy on real commits: [`whackiest-commit/docs/evaluation.md`](whackiest-commit/docs/evaluation.md).

### Part 2: the README Action

It reads the repository and a hackathon problem statement if there is one (a `.md` or `.txt` file with "problem", "statement", "brief" or "challenge" in its name, or the `statement` input). It then picks a category (AI/ML, fintech, web application, developer tool, mobile app or general) and writes sections for that category: Models, Datasets and Evaluation metrics for AI/ML; Transaction workflow and Security considerations for fintech; Features and Platforms for a mobile app. It also lists the languages, technologies, folders, scripts and environment variables it finds.

It never rewrites existing text. Its output sits between two marker lines, written in bold on lines of their own (Brownie 2 section start, Brownie 2 end), and is replaced on each run. Everything outside them is kept. A README with no markers keeps every line and gains one block after its intro. A run with no repo changes changes nothing. A marker name mentioned inside a sentence, like here, is not a marker.

It runs on every push to `main`, on pull requests from branches in this repo (the bot commits the refreshed README to the pull request branch, so it can be reviewed before merging) and on manual dispatch. A `GEMINI_API_KEY` repository secret is optional; it is used only to write a two-sentence summary for a repo that has no README yet, and only the detected facts are sent, never source code.

**Use it in another repo:** add `.github/workflows/readme.yml` with `permissions: {contents: write}`, a checkout step and `uses: V4RSH1TH-R3DDY/Kineon/readme-action@main` (the repo must be public, or in the same org). Pass `statement: path/to/problem.md` to point it at the hackathon problem statement.

**Try it locally:** `python3 readme-action/readme_gen.py --check` says whether the README is out of date; without `--check` it writes it. Tests: `uv run --no-project --with pytest python -m pytest readme-action/tests`.

**Limits:** the category is a keyword guess, and every file path counts. Kineon's `ios/` and `android/` folders make it a "Mobile app", although its model work would fit AI/ML. Category-specific sections it cannot fill from the code say "Needs the team's input" instead of making something up. It cannot read PDFs.

**How to show it:**

1. **The result:** the [generated block](#auto-generated-project-facts) near the end of this README (At a glance, Repository layout, Features, Scripts, Configuration, Quality and delivery) was written by the Action, not by hand.
2. **It runs by itself:** open the **Actions** tab and the **README** workflow. Each push to `main` has a green run, and the commit history shows `scribble: refresh generated README sections` by `whackiest-readme[bot]`.
3. **Live, in 2 minutes:** in **Actions → README → Run workflow**, run it on `main`. It finishes in about 15 seconds and says "README unchanged", because the README is already up to date. To show it updating, push a commit that adds a top-level folder or a script to `dashboard/package.json`, and the next run adds it to the block.
4. **It adapts to the project type:** give it a tiny ML repo with a problem statement:

   ```bash
   mkdir -p /tmp/ml-demo && cd /tmp/ml-demo && git init -q
   printf 'torch\nscikit-learn\n' > requirements.txt && echo "x = 1" > train.py
   echo "Train a classifier on a dataset of wrist motion. Report the accuracy of the model." > PROBLEM.md
   python3 <path to Kineon>/readme-action/readme_gen.py --root .
   cat README.md   # AI / ML project: Models, Datasets and Evaluation metrics sections
   ```

   Then make it fintech: `echo "A wallet app for payment and transaction ledger with bank transfer." > PROBLEM.md`, `echo stripe > requirements.txt`, `rm train.py README.md`, and run it again. It writes Financial use case, Transaction workflow and Security considerations instead. A repo that gives too few clues gets a plain "Software project" README.
5. **It keeps your text:** edit a line outside the block, run it again, and the edit stays.

### Part 3: observability

Set `KINEON_OBSERVABILITY_KEY` to a separate access key when starting the main API, then open `/observability` in the dashboard. For evaluation, share the dashboard URL and the observability key separately. Vite proxies requests to the API on port 8000 by default. If you serve a built dashboard, forward `/v2/observability/snapshot` to the same API instance as the application routes.

Keep the observability page open while you use Kineon in another tab or on a connected phone. On a demo instance with a test patient account, open `/account`, try a wrong password, sign in successfully, create a guardian invite, create a doctor code, and sign out. Watch the recent requests and totals change after each action. The wrong password appears as a `401` and a successful sign-in adds an active user.

The page refreshes every two seconds and shows completed `/v1` and `/v2` requests from the last 60 seconds, including HTTP 4xx and 5xx as failures. Active users are distinct verified accounts seen in that window. Metrics are held in memory for the main API process, so use one API worker for the evaluation. The recent activity table shows route templates and excludes patient identifiers and credentials.

## Known limits

- **Scores are uncalibrated.** The 0 to 100 scale has not been compared with clinician ratings.
- **The model is strict by design.** At the deployed cutoff it catches about one in five clearly visible tremor readings on Monipar patients, in exchange for almost no false alarms. Alerts build on many readings, and a lower cutoff (0.8) is available and tested.
- **The team's own tremor was imitated.** Real tremor examples come from public datasets (PADS, Monipar), which is why the demo replays them.
- **Activity separation by the rules alone has only seen PADS and synthetic data.** A very regular voluntary rhythm, such as steady brushing, can pass the rules as tremor; the model gate is what fixes this for watch windows. Walking, brushing, writing and eating are not named, because accelerometer data alone cannot name them reliably.
- **Calm Mode thresholds are guesses.** The outcome log is the data to tune them with.
- **The Hindi and Kannada text needs a native speaker** before it reaches a doctor.
- **The PDF is English only.** Its fonts cannot draw Indian scripts.
- **The iOS app is only partly checked on hardware.** It runs on one iPhone 17 and Apple Watch SE 3, and watch windows are scored end to end. The sample rate, battery use, all-day recording, offline queue and the SOS screen, patient/guardian role flows and the calm voice on the Tremor card have not been checked on a device (the calm voice code has not been compiled yet), and HealthKit under a free Apple ID is unconfirmed. SOS calls go through the dialer; it does not send alerts or share data with emergency contacts. The Swift package tests and the contract check need a Mac to run.
- **Guardians see alerts only while the app or page is open.** There is no server push (decided not to set up APNs or Firebase), so a guardian with the app closed is not told. For the demo, keep the guardian's phone on the Guardian home.
- **Server sign-in is new and basic.** No email verification, password reset or rate limiting; tokens sit in app preferences, not the Keychain/Keystore. Use it on a trusted network only.
- **The app's local sign-in is a demo.** Onboarding accounts are stored locally and have no password. Guardian patient-code links are checked only against patients on the same phone; the code is not a server-verified identity, and there is no backend guardian consent or audit flow. The phone keeps the original medical details. Live approval files a copy in the database. Hospital records require an external integration. Signed reports come from the dashboard.
- **The watch cannot run live all day.** All-day data comes from the watch's sensor recorder: no heart rate or gyroscope, and it arrives minutes late.
- **The doctor access flow is for demos.** Saved doctor endpoints use a shared clinic key. The original patient endpoints still allow legacy data access without identity verification. Use synthetic data until the service verifies patient and clinician identities and protects the patient API.
- **The Android app has not run on a device.** Budget phones may not deliver a steady 50 Hz; the phone test refuses recordings measured below 45 Hz (a provisional threshold). Queued readings retry only while the app is open (no background job yet), and there is no Wear OS app.
- **The signing key is an unencrypted file, and Ed25519 is not post-quantum.** Production needs a KMS or HSM and a post-quantum scheme.

## Data

Signal processing was checked against the [PADS Parkinson's Disease Smartwatch dataset](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/), which is licensed CC BY-NC-SA 4.0 (non-commercial). It is not in this repository. To reproduce the checks, download it into `backend/data/pads/` and run `scripts/eval_pads.py`. Do not ship models trained on it in a commercial product without checking its terms. The external patient test uses [Monipar](https://zenodo.org/records/8104853) (CC BY 4.0) with `scripts/eval_monipar.py`. How PADS is converted for training, and which other public datasets fit: `docs/pads-evaluation.md` and `docs/public-datasets.md`.

## Layout

```
backend/app/        FastAPI app: sense/ (scoring, features, model gate, history), twin/ (baseline),
                    store/, trust/ (signing), report/, voice/, auth.py, clinical.py, observability.py
backend/control_plane/  privacy-first control plane: OIDC, PostgreSQL, encrypted relay
backend/tests/      pytest suite
dashboard/          React doctor dashboard, Kineon Clinic (/clinic), guardian, account, labeller, observability
contracts/          openapi.json (demo API) and control-plane.openapi.json
ios/                Swift: TremorKit (shared package), TremorTrack (iPhone), TremorTrackWatch, KineonGuardian
android/            Kotlin: core (shared JVM module, like TremorKit), app (Jetpack Compose)
core/neurosense/    Rust port of the scorer and the model, for the iPhone
scripts/            contract dump, PADS/Monipar evaluation and replay, training-set builder, exports, demo seeding
notebooks/          Colab notebook that trains and compares the tremor models
whackiest-commit/   Brownie 1: commit classification tool
readme-action/      Brownie 2: README generator (GitHub Action)
docs/               research, model and positioning, training guides, voiceover scripts
```

More reading: [model plan and moats](docs/model-moats-and-positioning.md) · [look-alikes and false positives](docs/false-positives.md) · [clinical methods](docs/clinical-methods-and-pivot.md) · [PADS evaluation](docs/pads-evaluation.md) · [project report](docs/project-report.md) · [training](Model_Training.md)

## Auto-generated project facts

**Brownie 2 section start**

_Generated by the wHACKiest README Action. Edit outside the Brownie 2 markers; edits inside are overwritten._

## At a glance

- **Category:** Mobile app (also: Web application, Developer tool)
- **Languages:** Python, Swift, Kotlin, TypeScript, Rust
- **Technologies:** FastAPI, NumPy, Pydantic, React, SQLAlchemy, Vite, pytest

## Repository layout

```
.github/                1 file
android/                70 files
backend/                91 files
contracts/              2 files
core/                   19 files
dashboard/              44 files
docs/                   18 files
handover/               8 files
ios/                    104 files
notebooks/              2 files
readme-action/          3 files
scripts/                20 files
whackiest-commit/       54 files
```

## Features

_Needs the team's input: What a user can do on the device._

## Platforms and devices

_Needs the team's input: Supported OS versions, devices tested and known gaps._

## Scripts

- `cd dashboard && npm run dev`: `vite`
- `cd dashboard && npm run build`: `tsc -b && vite build`
- `cd dashboard && npm run lint`: `oxlint`
- `cd dashboard && npm run preview`: `vite preview`
- `cd dashboard && npm run gen`: `npx --yes openapi-typescript ../contracts/openapi.json -o src/api-types.ts`

## Configuration

Environment variables read by the code:

- `BASE_URL_ENV`
- `CONTROL_DATABASE_PASSWORD_FILE`
- `CONTROL_OIDC_ALGORITHM`
- `CONTROL_OIDC_JWKS_FILE`
- `CONTROL_OIDC_JWKS_URL`
- `CONTROL_OIDC_ORG_CLAIM`
- `CONTROL_OIDC_ROLE_CLAIM`
- `EDITOR`
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_MODEL`
- `ELEVENLABS_VOICE_ID`
- `GEMINI_API_KEY`
- `GIT_INDEX_FILE`
- `KINEON_API`
- `KINEON_CAPTURE_DIR`

## Quality and delivery

- Tests are present in the repository.
- CI: `readme.yml`.
- A Dockerfile is provided.

**Brownie 2 end**

## Team

Built for the **wHACKiest 2026 edition** by:

| | |
|---|---|
| **Mukul Prasad** | [@MUKUL-PRASAD-SIGH](https://github.com/MUKUL-PRASAD-SIGH) |
| **Varshith Reddy** | [@V4RSH1TH-R3DDY](https://github.com/V4RSH1TH-R3DDY) |
| **Aniket Agarwal** | [@aniketaggarwal](https://github.com/aniketaggarwal) |
| **Arjit Shivshankar** | [@Arjit-Dot](https://github.com/Arjit-Dot) |

Kineon tracks tremor; it does not diagnose or treat. Every medical decision stays with the doctor.
