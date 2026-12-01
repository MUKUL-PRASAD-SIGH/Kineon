### Kineon / TremorTrack+ — Audit & Hackathon Execution Plan

Nov 29, 2026 · Mukund Gaur

## Progress tracker

Last updated: 1 Dec 2026 (iOS hardware row). The Android work was done on the feature branch `android-kotlin-port` and merged into `main` through PR #1 (https://github.com/MUKUL-PRASAD-SIGH/Kineon/pull/1). Start new work from `main`, on a new branch per task ID.

**How to read the boxes:** `[x]` = done and checked, with the evidence noted next to it. `[ ]` = not done. `[ ] 🟡` = partly done; the note says what is missing. Tick a box only after its test or acceptance check has actually passed, and write down how you checked it.

| Area | Progress |
| --- | --- |
| Phase 0–7 (hack-day tasks A, B, C, D) | 1 Dec: B1, B2 and B4 partly done (capture mode and labeller page, `features.py`, training-set builder, Colab notebook, model gate). Waiting on team recordings (D2) and a trained model (B3). No CI, no Dockerfile, no `design/tokens.json` yet. |
| iOS on hardware | 🟡 1 Dec: installed on iPhone 17 + Watch SE 3; watch windows scored by the backend (commit `30bd9ff`, 1 Dec 2026). The same commit added SOS calling, emergency contacts and required health details at sign-up. Sample rate, battery use and the device test log are not recorded yet. |
| Android (E1–E5) | E1, E1b, E3, E4 code written. E2 code written, not run on a device. E5 (Wear OS) not started. See "Android status and handover". |
| Phase 8 (stretch) | Not started. |

**What is left, in order** (each item links to its task below; tick the task, not this list):

1. Gate: P0.1 rules answer, P0.2 iPhone/Watch on hardware, P0.3 keys and PADS, P0.4 CI. Android: run the emulator checklist (E1/E2).
2. Critical path, brushing vs tremor: B1 capture → D2 team recordings → B2 features v2 → B3 train and evaluate → B4 integrate.
3. Live path: C1 WebSocket `/v2` → A2 watch 1 s frames → C2 stage view → C3 quality light and naive panel → A3 live screens. UI0 tokens first.
4. Doctor view, Calm and trust: B5 baseline v1, C4 doctor view, D1 + A4 Calm Mode, D3 report QR, C5 verify page and tamper demo, B6 PADS replay.
5. Deploy and security: C6 Docker/AWS with laptop fallback, C7 minimum auth.
6. Android remaining: real-phone runs (E2), quality light, WorkManager retry, instrumented sensor test, unit-conversion test, CI job; Wear OS (E5) is stretch.
7. Polish: A5 phone test polish, UI/UX checklist, native-speaker review of hi/kn (Tamil optional), D4 slides.
8. Phase 6 freeze and 3 clean runs, Phase 7 rehearsals, then Phase 8 stretch only after Phase 7 passes.

> **⚠ Handover note for the next person:** the Android app has **never been run on an emulator or a phone**. Its code compiles, `./gradlew test assembleDebug lintDebug` passes (51 JVM tests, 0 lint errors), and the API client passed 6 live tests against the real backend. The screens themselves have not been seen. **Before building any further Android feature, run the manual emulator checklist in "Android status and handover" and fix what breaks.** It was skipped on 29 Nov because the build machine had no disk space for an emulator.

## Executive summary

Kineon is about 60% of the way to the demo in the deck. The backend, scoring engine, dashboard and Rust port all pass their tests. The demo moments judges will remember are not built yet. These are the live spectrum, the "typical tracker vs TremorTrack+" panel, PADS replay and the QR-verified report. Nothing has run on a real iPhone or Watch. **Update, 1 Dec:** the Swift app now runs on an iPhone 17 and Apple Watch SE 3, and watch windows reach the backend and are scored (commit `30bd9ff`, 1 Dec 2026).

**Verdict by layer**

- **Solid (tested here today):** FastAPI backend, 92/92 pytest pass. Rust NeuroSense, 5/5 cargo tests pass, matching the Python reference. Dashboard builds and lints clean.
- **Written but unproven:** the whole Swift iPhone + Watch app (about 6,200 lines incl. tests). It has never been compiled on a device in this repo's history.
- **Missing:** XGBoost model, WebSocket live stream, real auth, deployment, CI and an Android app. Also missing: the dashboard's live waveform/spectrum, the naive-tracker comparison, PADS replay, QR verify and Tamil.
- **Update, 29 Nov (later the same day):** the Android app now exists in `android/` (Kotlin + Jetpack Compose). It builds and passes its JVM tests, but it is written-but-unproven like the Swift app: it has not run on an emulator or phone.

**Top 5 risks, in order**

1. **The winning moment fails today.** A steady synthetic 4 Hz brushing stroke at 0.25 g scored **69.2, activity "resting"**, as tremor (probe run 29 Nov). The repo even has a test that asserts this known limit. Fixing brushing/writing/stirring separation is the single most important task.
2. **Hackathon rules.** The ideathon deck says "blueprint today, no code yet", but the repo has commits from 24–26 Nov. Confirm with the organisers in writing whether pre-built code is allowed on hack day. If it is not, this plan becomes a rebuild plan and the repo is your reference design.
3. **iOS hardware is unproven.** Watch install, HealthKit signing on a free Apple ID, and 50 Hz streaming under a workout session are all untested. A failure here kills the live demo.
4. **Live path is polling, not streaming.** The dashboard polls every 5 s and the score needs a 10 s window. That makes the stage experience feel 10–15 s late, unless you add a WebSocket and 1 s feature updates.
5. **Security is demo-grade.** Patient routes (`/v1/windows`, timeline, baseline, doses) have no auth. The clinic key is one shared secret. Judges in a health track will ask.

**What wins:** one narrow, rehearsed, honest demo. A real watch on a wrist, a live spectrum on the projector, and the system refusing to call brushing a tremor while a naive panel beside it gets it wrong. Then a 14-day doctor view and a signed PDF whose tampered copy fails a QR check. Android is a credible second platform via a phone-only test, not a full port, inside the 48 hours.

## Audit method and evidence

The audit read the source, ran every test suite that runs on Linux, and probed the scorer directly. README claims were only accepted where code or a test backed them.

| Check | Command | Result (29 Nov 2026) |
| --- | --- | --- |
| Backend tests | `cd backend && uv run pytest` | 92 passed, 1 deprecation warning |
| Rust core tests | `cd core/neurosense && cargo test --locked` | 5 passed, incl. `matches_python_reference_windows` |
| Dashboard type check + build | `npm ci && npm run build` | Built, 250 kB JS (78 kB gzip) |
| Dashboard lint | `npm run lint` | Clean |
| Swift tests | `swift test` in `ios/TremorKit` | Not run: needs macOS + Xcode 26 |
| Scorer probe | synthetic windows through `score_window` | Steady 4 Hz brushing → `ok`, score 69.2, "resting". Stirring → refused. 5 Hz rest tremor → 21.0. Still hand → 2.0, but reports 11.0 Hz from noise |
| CI | `.github/` | None exists |
| Git history | 12 commits, 24–26 Nov, authors V4RSH1TH-R3DDY and Aniket | One branch, `main` |

**Inputs used:** `CLAUDE.md`, `README.md`, `Model_Training.md`, all four `docs/` files, `contracts/openapi.json`, all backend, Rust, dashboard and iOS source. Also your four decks, the Live Demo Plan spreadsheet and the 14-page Startup Brief. The master prompt you attached was cut off at section 3B ("Demo"); this plan covers its listed sections and the obvious remainder.

**Not verified:** anything on Apple hardware, the ElevenLabs API (never called), the PADS evaluation (dataset not in repo), and AWS (nothing deployed).

## As-built architecture

Only the iPhone talks to the backend; the Watch relays through it over WatchConnectivity. The dashboard is the only client proven to work end to end.

```mermaid
flowchart TB
  classDef ok stroke:#15803d,stroke-width:2px
  classDef wip stroke:#b45309,stroke-width:2px,stroke-dasharray:6 4
  classDef miss stroke:#b91c1c,stroke-width:2px,stroke-dasharray:2 4
  W["Apple Watch app<br/>UNTESTED · 50 Hz workout session"]:::wip
  P["iPhone app<br/>UNTESTED · relays watch, Outbox"]:::wip
  A["Android app<br/>BUILT · JVM-tested, not run on a device"]:::wip
  D["Doctor dashboard<br/>BUILT · no live spectrum yet"]:::ok
  subgraph BE["FastAPI backend · 92/92 tests pass"]
    NS["NeuroSense rules<br/>DONE · brushing can pass"]:::ok
    NT["NeuroTwin baseline<br/>PARTIAL"]:::wip
    CM["Calm Mode rules<br/>DONE · untuned"]:::ok
    LC["Links + consent<br/>DONE · demo grade"]:::ok
    SR["Signed reports<br/>DONE · no QR yet"]:::ok
    WS["Live WebSocket<br/>MISSING"]:::miss
    XG["XGBoost gate<br/>MISSING"]:::miss
    AU["Auth<br/>PARTIAL · patient routes open"]:::wip
  end
  DB["SQLite store<br/>DONE · 14 tables"]:::ok
  EL["ElevenLabs voice<br/>UNTESTED"]:::wip
  RS["Rust NeuroSense<br/>BUILT · not wired in"]:::wip
  AWS["AWS deployment<br/>MISSING"]:::miss
  W -. WatchConnectivity .-> P
  P -. "HTTP /v1, untested" .-> BE
  A -. "HTTP /v1, live-tested from JVM" .-> BE
  D <-- "polls every 5 s" --> BE
  BE --> DB
  BE -.-> EL
  BE -. not deployed .-> AWS
```

Legend: solid green = built and tested · dashed amber = written, partial or not run · dotted red = missing. Rust NeuroSense has no connection: nothing calls it yet.

The Rust engine reproduces the Python scorer but nothing calls it, so it is a second implementation to keep in step, not a running part. Duplicate-calculation risk: Python `score.py`, Rust `lib.rs`, and the phone's live display in `LiveTremor.swift` each compute frequency. Make the server the single source for every number shown. PADS is used offline only, via `scripts/eval_pads.py`.

## Functionality inventory

Of 19 modules, 4 are DONE, 10 PARTIAL, 2 UNTESTED and 3 MISSING. (1 Dec: modules 10 and 11 moved from UNTESTED to PARTIAL after running on hardware.) Status keys: DONE = code plus passing tests; PARTIAL = real code, incomplete or disconnected; UNTESTED = code never executed; MISSING = absent.

| # | Module | What exists | Status | Evidence | Tests | Remaining work |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Backend & API | 30 routes, all implemented, `_todo` 501 pattern | DONE | `backend/app/main.py` | `test_api.py`, `test_links.py` | WebSocket, `/v1/replay`, features in `ScoreResult`, auth on patient routes |
| 2 | Signal processing | Quality gate (rate, length, flatline, clipping, HF artefact), Welch 3–12 Hz, 3-subwindow band | DONE (rules) | `sense/score.py` `score_window`, `_classify` | `test_sense.py` (8), `test_activity.py` | Gyro features, amplitude/orientation cues, hide Hz on near-zero windows |
| 3 | AI/ML, XGBoost | Training guide only | MISSING | `Model_Training.md`; no `.ubj`, no `windows.csv` | None | Label data, train, grouped eval, integrate behind rules |
| 4 | Rust NeuroSense | Scorer, baseline, Calm port, C FFI, CLI; model hook returns `model_unavailable` | PARTIAL | `core/neurosense/src/lib.rs`, `ffi.rs`, `neurosense.h` | 5 cargo tests vs Python fixtures | Not called by backend or iOS. Decide: wire it in or freeze it as future |
| 5 | NeuroTwin baseline | Median of last 200 ok windows, all activities | PARTIAL | `twin/baseline.py` | `test_store_twin.py` | Rest-only baseline, time-of-day bands, min-history rule, deviation z-score |
| 6 | Database | Single-file SQLite, 14 tables incl. audit, links, reviews | DONE (demo) | `store/db.py` | `test_store_twin.py`, `test_links.py` | No migrations; raw windows not kept for training; Postgres is future |
| 7 | Auth & security | Shared clinic key (constant-time compare), patient device key, hashed link codes | PARTIAL | `main.py` `clinic_access`, `_same` | `test_links.py` | Patient routes open; no rate limit; no HTTPS; no per-user identity |
| 8 | Consent & care team | Consent create/revoke gating exports; 6-digit two-sided live link, 24 h expiry | DONE (demo) | `main.py` `/v1/links`, `/consent` | `test_links.py`, `test_report_export.py` | Purpose-based consent UI in hi/kn; emergency-contact role designed only |
| 9 | Clinician dashboard | Connect, saved record, history chart, dose overlay, review queue, live sharing, signed export, in-browser verify | PARTIAL | `dashboard/src/PatientView.tsx`, `Chart.tsx`, `LiveSharing.tsx` | Build + lint only, no unit/E2E tests | Live waveform + spectrum, naive panel, quality light, replay button, QR, polish |
| 10 | iPhone app | 18 SwiftUI files: login (local), onboarding, Today, live phone tremor, history, doses, medical, account, report export, alerts | ~~UNTESTED~~ PARTIAL (runs on iPhone 17, 1 Dec) | `ios/TremorTrack/*.swift` | TremorKit tests exist, never run here | Device test log, run on stage network, check SOS and sign-up on device |
| 11 | Apple Watch app | 50 Hz CoreMotion under `HKWorkoutSession`, `CMSensorRecorder` all-day, dose, Calm haptics, WatchConnectivity | ~~UNTESTED~~ PARTIAL (runs on Watch SE 3, 1 Dec; windows scored) | `ios/TremorTrackWatch/*.swift` | `WatchWireTests.swift` | Verify sample rate, battery, latency |
| 12 | Android app | ~~Nothing~~ 29 Nov: Kotlin `:core` + Compose `:app`, all iPhone screens except the watch | ~~MISSING~~ UNTESTED on device | `android/` | 51 JVM tests incl. contract check and MockWebServer API tests; 6 live-backend tests pass | Emulator + real-phone runs, quality light, instrumented sensor test, background retry, CI, Wear OS |
| 13 | Offline & sync | `Outbox` on-disk retry queue; `transferUserInfo` watch queue; dedupe by `watch_upload_id` | PARTIAL | `TremorKit/Outbox.swift`, `db.py add_score` | Swift tests (not run) | Airplane-mode test on device |
| 14 | Reports & crypto | SHA-256 + Ed25519 signed PDF/CSV/PNG; `GET /v1/verify/{digest}`; browser hashing | PARTIAL | `trust/signing.py`, `report/render.py` | `test_report_export.py` | Verify QR in PDF, public verify page, tamper demo file |
| 15 | Calm Mode & voice | Rule decision, outcome log, ElevenLabs client with cache and `kn.mp3` fallback; Watch haptic breathing | PARTIAL | `calm.py`, `voice/calm.py`, `CalmView.swift` | `test_calm_review.py`, `test_voice.py` (mocked) | Pre-generate audio; never called real API |
| 16 | Localisation | en/hi/kn report strings, machine-written | PARTIAL | `report/summary.py` | `test_report_export.py` | Native-speaker review, Tamil, Indic PDF fonts |
| 17 | Testing & automation | Good backend unit tests; Rust parity tests | PARTIAL | `backend/tests/`, `core/neurosense/tests/` | — | CI, dashboard tests, E2E, device test log |
| 18 | Deployment | Local `uvicorn` only | MISSING | — | — | Docker, AWS, HTTPS, local fallback switch |
| 19 | Demo infrastructure | Seeded 14-day illustrative patient; voiceover scripts | PARTIAL | `store/seed.py`, `docs/*voiceover*` | — | Replay mode, naive panel, stage checklist, backup video |

## Gap analysis

The gaps that cost the demo most are activity separation and the live path. Security and ML rigour matter most in judges' Q&A.

**Critical (blocks the 4-minute demo)**

- Brushing, writing and stirring separation is unreliable. The rule passes any narrow, stable 3–12 Hz peak. `activity` is only `resting`/`unknown`, decided by low-band energy alone, so the brushing window was called "resting". The demo script's "Brushing — not counted" label has no code path at all.
- No live waveform, spectrum, quality light or naive-tracker panel on the dashboard. `ScoreResult` returns no spectrum or features, so the dashboard cannot draw them.
- No WebSocket. Dashboard polls `/live` every 5 s; live points expire after 120 s.
- No PADS "Replay patient" route or button.
- No QR on the PDF and no tamper-demo flow on stage.
- iOS and Watch never built on hardware.

**Major incomplete**

- XGBoost absent; Rust core not connected to anything.
- Baseline mixes all activities and has no minimum history. One day of data gives a misleading "usual level".
- Calm thresholds are guesses; voice audio never generated.
- Phone app sign-in is a local demo account.

**Security and privacy**

- `POST /v1/windows`, `GET /v1/patients/{id}/timeline`, `/baseline`, `/doses`, `/calm/*` accept anyone who knows a patient ID.
- One shared `KINEON_CLINIC_KEY` for all clinicians; no per-doctor identity or audit attribution.
- Signing key is an unencrypted PEM on disk. Fine for a demo; say so.
- No HTTPS; README tells you to bind `0.0.0.0` on a trusted network.
- No rate limiting on the 6-digit link code (attempts are counted per link; check the cap holds).

**Clinical and honesty**

- Score scale is uncalibrated. Never show a number without the "tracking, not diagnosis" line.
- Dominant Hz is printed even for near-zero windows (11.0 Hz on a still hand). Hide it below a score floor.
- PADS is CC BY-NC-SA: demo and research only, cite on screen.

**UX/UI**

- Dashboard CSS is hand-written (322 lines), functional and plain. It is not projector-ready: small type, no dark stage mode, no big-number tiles.
- No empty, loading or error states designed for stage failure.
- Hindi and Kannada are machine text; the PDF can't render them.

**Platform**

- Free Apple ID: 7-day app expiry, no push, HealthKit may not sign.
- Watch background refresh is about every 30 min; all-day data arrives late.
- No Android at all.

**Testing and delivery**

- No CI; Swift tests never executed; no dashboard tests; no end-to-end test; no device test log.
- No Dockerfile, no deployment, no fallback switch between AWS and laptop.

## Winning strategy

Win on trust, not features: show that Kineon knows when not to score, and prove it live against a naive tracker. Track 3 ("Know Thyself": personal data, insights, nudges, privacy) rewards exactly that story.

**1. One hero moment, engineered to never fail.** Brushing, writing and stirring next to a naive panel shouting "TREMOR". Train the activity model on exactly those three motions, recorded by all four of you, many times. Narrow and reliable beats broad and flaky. Only offer "try to fool it" to judges after 10+ different people pass.

**2. Honesty as a feature.** Say "this is me imitating" for the mimic and "real patient data, PADS, CC BY-NC-SA" for replay. Label the 14-day patient "illustrative". Show the abstention reason on screen: "Insufficient data — watch loose". The line: "It knows when it doesn't know."

**3. Rigour judges can check.** One slide with grouped-by-participant evaluation, a confusion matrix by activity, and false-positive rate during voluntary movement. Report real numbers only, with the sample size. A team that shows a weak but honest number beats one that claims 98%.

**4. Track 3 boxes ticked explicitly.**

- Personal data: per-patient baseline (NeuroTwin) with "your usual" band.
- Insights: "Tremor was lower in the 2 hours after your 8 am dose on 5 of 7 days (observational)".
- Nudges: Calm Mode haptic breathing plus Kannada/Hindi voice.
- Privacy: purpose-based consent, one-tap revoke, audit log, signed tamper-evident export, data stays patient-approved.

**5. Prize tech used visibly.** ElevenLabs voice (Kannada, Hindi) and AWS hosting with a PADS read from AWS Open Data. Put both logos on the architecture slide only if they are really used.

**6. Two platforms, credibly.** iPhone + Watch live; Android phone running the 30-second phone test against the same backend. That answers "what about the 95% of India on Android?" in one sentence.

**7. Professional polish where eyes land.** Projector-grade dashboard (dark stage mode, 64 px score, colour-blind-safe quality light), clean app screens, one consistent design system across iOS, Android and web.

**8. Rehearse the failure paths.** Hotspot, laptop fallback, second iPhone with offline replay, and a recorded perfect run. Judges forgive a switch to backup; they do not forgive dead air.

**Pitch structure (4 min + Q&A):** Hook → Rest → Tremor → Calm → The trick → Honesty → Real patient → Doctor view → Trust + export → Voice → Moat line. This is the existing Live Demo Plan order; keep it.

**Q&A prep (have one-line answers):** Is it a medical device (CDSCO)? How is it different from StrivePD? What is the accuracy, on how many people? Why not on-watch ML? How is data protected (DPDP)? What does a clinic pay? How do you get Indian data?

## Workstreams: parallel and sequential

Four people work in parallel for H0–H18, then everyone works sequentially on integration and rehearsal. With three people, merge C and D as the brief says, and drop Android to the stretch phase.

```mermaid
gantt
  title Hack day: streams run in parallel until the H18 freeze (critical path marked crit)
  dateFormat H
  axisFormat H%H
  section A Watch/iOS
  A1 Install, smoke test   :a1, 0, 2h
  A2 1 s frames (after A1) :a2, after a1, 4h
  A3 Live screens          :a3, 6, 4h
  A4 Calm (after D1)       :a4, 10, 4h
  A5 Phone test polish     :a5, 14, 4h
  section B Signal/ML
  B1 Capture mode          :crit, b1, 0, 2h
  B2 Features v2           :crit, b2, 2, 4h
  B3 Train + B4 Integrate  :crit, b3, 6, 4h
  B5 Baseline v1           :b5, 10, 4h
  B6 PADS replay           :b6, 14, 4h
  section C Backend/web
  C1 Live socket /v2       :c1, 0, 2h
  C2 Live stage (after C1) :c2, after c1, 4h
  C3 Quality light, naive  :c3, 6, 4h
  C4 Doctor view           :c4, 10, 4h
  C5 Verify, C6 Deploy, C7 Auth :c5, 14, 4h
  section D Voice/report/Android
  D1 Voice + UI0 tokens    :d1, 0, 2h
  D2 Record team clips     :crit, d2, 2, 4h
  E1 Android skeleton      :e1, 6, 4h
  D3 Report QR + E2 Phone test :d3, 10, 4h
  D4 Slides                :d4, 14, 4h
  section All (sequential)
  Freeze, 3 clean runs, fixes, backup video :f1, 18, 3h
  5+ timed rehearsals      :f2, 21, 3h
```

Critical path: B1 → D2 → B2 → B3 + B4. A slip here moves the whole demo.

The critical path is the activity gate. It needs capture mode (B1) and team recordings (D2) before features (B2), training (B3) and integration (B4) can finish. Start D2 recordings as soon as B1 works, even before H2.

**Sequential dependencies (hard waits)**

| Task | Waits for | Why |
| --- | --- | --- |
| Everything | P0.1 rules answer | Decides reuse vs rebuild |
| A2 Watch 1 s frames | A1 install | Needs a working device build |
| C2 Live stage view | C1 WebSocket | Needs frames to draw |
| B3 Train gate | B2 features + D2 clips | Needs data and extractor |
| B4 Integrate | B3 | Needs a model that passes its gate |
| A4 Calm end to end | D1 voice assets | Needs cached audio |
| C4 Doctor view | C2 | Shares the component kit |
| E2 Android phone test | E1 skeleton | Needs the generated client |
| Phases 6 and 7 | All of Phases 1–5 | Integration and rehearsal |

**Safe in parallel (no shared files):** A3 with B3 and C3; B5 with C4 and A4; B6, C5, C6, C7, A5 and D4 with each other. **Merge-conflict hot spots:** `backend/app/main.py` (C1, C7, B6 all add routes) and `schemas.py`. Give C ownership of both; others send small PRs through C.

## Step-by-step plan

The plan has 9 phases: a pre-hack gate, six 24-hour build phases, and a stretch phase. Every task has an ID, owner, type, dependencies, substeps, a test and an acceptance check. **\[P\]** = runs in parallel with the other streams' tasks in the same phase. **\[S\]** = sequential; it waits for the listed task. Hours count from hack-day start (H0).

**Contract rule for every task:** v1 routes and schemas stay frozen (`test_contract_reference.py` enforces this). All new endpoints go under `/v2/`. After any schema change run `dump_openapi.py`, `npm run gen`, update `Models.swift`, run `ContractTests`. Since 29 Nov also update `android/core/.../Models.kt` and run `./gradlew :core:test` (its `ContractTest`).

### Phase 0 — Before hack day (gate, sequential)

- [ ] **P0.1 Confirm the rules \[S, all, blocks everything\]**
  - [ ] 1. Email the organisers: is code written before hack day allowed, or must it be built in the 24 h?
  - [ ] 2. Keep the written reply in the repo wiki.
  - [ ] 3. If not allowed: treat this repo as the reference design, start a fresh repo at H0, and port module by module in this plan's order.
  - [ ] Acceptance: a written answer exists.

- [ ] **P0.2 Hardware and accounts \[P, A\]**
  - [ ] 🟡 1. One Mac with Xcode 26+, the demo iPhone (iOS 26) paired with the Watch (watchOS 26, Series 6+).
  - [ ] 2. Enable Developer Mode on both; copy `Local.xcconfig.example` to `Local.xcconfig` with team ID and bundle prefix.
  - [ ] 3. Run `cd ios/TremorKit && swift test`. Fix failures before H0.
  - [ ] 🟡 4. `xcodegen`, build `TremorTrackPhoneOnly` to the phone, then `TremorTrack` with the Watch. 1 Dec: `TremorTrack` runs on iPhone 17 + Watch SE 3 (commit `30bd9ff`, 1 Dec 2026); no device log row yet.
  - [ ] 5. Note the free-Apple-ID 7-day expiry date; reinstall the day before.
  - [ ] Test: app launches on both devices; Watch shows a live reading with "Simulated signal" off.
  - [ ] Acceptance: a device test log row (device, OS, build, result) for each target.

- [ ] **P0.3 Keys and data \[P, B + D\]**
  - [ ] 1. ElevenLabs key; confirm the model id supports Kannada (`ELEVENLABS_MODEL`).
  - [ ] 2. Download PADS v1.0.0 to `backend/data/pads/`; run `scripts/eval_pads.py`; save the output table.
  - [ ] 3. AWS account, region `ap-south-1`, billing alert at a low limit.
  - [ ] Acceptance: `eval_pads.py` output saved; one test audio file plays.

- [ ] **P0.4 Repo hygiene \[P, C\]**
  - [ ] 1. Add `.github/workflows/ci.yml`: pytest, `cargo test`, dashboard build + lint, and on a macOS runner `swift test`.
  - [ ] 2. Branch rule: one branch per task ID, PR into `main`, CI green to merge.
  - [ ] Acceptance: CI badge green on `main`.

### Phase 1 — H0–H2 Foundation (all four streams in parallel)

- [ ] **A1 Install and smoke test \[P, A\]** — install fresh build to iPhone and Watch; start a workout session; confirm samples arrive at the phone. Test: phone counter `windowsReceived` increases every 10 s. Acceptance: 3 consecutive windows scored by the backend.
  - [ ] 🟡 Install a fresh build on the iPhone and Watch. 1 Dec: done on iPhone 17 + Watch SE 3 and windows were scored (commit `30bd9ff`, 1 Dec 2026). The 3-window acceptance check is not recorded.
  - [ ] Start a workout session and confirm samples arrive at the phone.
  - [ ] Test: phone counter `windowsReceived` increases every 10 s.
  - [ ] Acceptance: 3 consecutive windows scored by the backend.

- [ ] 🟡 **B1 Capture mode for training data \[P, B\]** (1 Dec, branch `training-pipeline`: steps 1–3 and the test done; first recordings left)
  - [x] 1. Add `KINEON_CAPTURE_DIR`. Built differently: no new upload route; `/v1/windows` and `/v1/phone-test` also append the raw window to `<dir>/<date>.ndjson` when it is set (`app/capture.py`), so the apps need no change. When set, `POST /v2/capture` stores raw accel + gyro, sample rate, timestamps, `participant_id`, `session_id` and `label` as NDJSON.
  - [x] 2. Add `POST /v2/capture/label` (and `GET`) to set the current label per patient id, plus `unsure` and `none` (`rest`, `tremor_mimic`, `postural_bottle`, `brushing`, `writing`, `stirring`, `walking`, `waving`, `typing`, `other`).
  - [x] 3. A tiny labeller page in the dashboard: big buttons per label, a timer, current participant. `dashboard/src/Labeller.tsx` at `/capture`; checked 1 Dec in a headless browser against a live backend (label set, window saved, count shown, no console errors).
  - [x] Test: pytest posts 3 windows under 2 labels and reads back 3 rows with the right labels. `tests/test_capture.py`, passing 1 Dec.
  - [ ] Acceptance: one 60 s session per label recorded by one team member.

- [ ] **C1 v2 live channel \[P, C\]**
  - [ ] 1. `POST /v2/frames`: the phone sends 1 s frames (last 2–4 s of 50 Hz accel + gyro).
  - [ ] 2. Server keeps a rolling 10 s buffer per patient; every 1 s computes spectrum (0–25 Hz), features, quality light, NeuroSense verdict and the naive score.
  - [ ] 3. `WS /v2/ws/live/{pid}` pushes a `LiveFrame` JSON each second. Auth: clinic key plus the approved link token, same as `/v1/doctor/.../live`.
  - [ ] 4. 10 s windows still go to `/v1/windows` for history, unchanged.
  - [ ] Test: pytest with `TestClient.websocket_connect` receives frames in order after 5 posts; rejects a missing token with close code 4401.
  - [ ] Acceptance: p95 end-to-end latency phone → dashboard under 1.5 s on a hotspot.

- [ ] **D1 Voice assets \[P, D\]**
  - [ ] 1. Generate Calm Mode scripts and the weekly summary in Kannada, Hindi and English with ElevenLabs.
  - [ ] 2. Save to `KINEON_VOICE_CACHE` (hand-made `kn.mp3` is served first) and to the phone bundle.
  - [ ] 3. Ask a native speaker to check both scripts; record who checked.
  - [ ] Optional: Tamil strings and audio (listed as missing in the audit; not needed for the demo).
  - [ ] Test: `GET /v1/calm/script?lang=kn` returns audio with no API key set.
  - [ ] Acceptance: audio plays offline on laptop and phone.

- [ ] **UI0 Design tokens \[P, D with A, H0–H2\]** (see "Professional UI/UX system")
  - [ ] 1. Write `design/tokens.json` with the colours, type sizes, radius and spacing from that section.
  - [ ] 2. Export it to CSS variables (dashboard), Swift (iOS) and Compose. Android's `ui/Theme.kt` already uses the same colour values, typed by hand.
  - [ ] 3. Mock up the Live stage view and Watch screen before coding, so A and C build to the same picture.
  - [ ] Test: a script checks the exported files match `tokens.json`.
  - [ ] Acceptance: dashboard, iPhone and Android all take their colours from the tokens.

### Phase 2 — H2–H6 Live path end to end

- [ ] **A2 Watch 1 s frames \[S after A1, A\]**
  - [ ] 1. In `MotionCapture.swift`, keep a ring buffer; every 1 s send the last 2 s via WatchConnectivity `sendMessage` (low latency), keep `transferUserInfo` for 10 s windows (guaranteed).
  - [ ] 2. In `PhoneWatchLink.swift` forward frames to `/v2/frames`; drop frames when offline (they are display-only), never drop 10 s windows.
  - [ ] 3. Measure the real sample rate; reject the session if under 45 Hz.
  - [ ] Test: log timestamps on watch, phone and server for 60 s; compute latency and drop rate.
  - [ ] Acceptance: ≥ 95% frames delivered, median latency under 1 s.

- [ ] 🟡 **B2 Shared feature extractor \[P, B\]** (1 Dec, branch `training-pipeline`: steps 1–3 done; angle-drift test and timing left)
  - [x] 1. New `app/sense/features.py` used by both training and inference (`scripts/build_training_set.py` uses it; live inference waits for B4). Keep the six features from `Model_Training.md`.
  - [x] 2. Add: gyro tremor-band RMS and gyro/accel ratio; spectral entropy (3–12 Hz); harmonic ratio (power at 2× the peak); amplitude-envelope coefficient of variation; gravity-vector angle drift over the window (wrist rotation in brushing and stirring); low/tremor band ratio; per-axis dominance; zero-crossing interval CV.
  - [ ] 🟡 3. Version it: `FEATURE_VERSION = 2` (done; Rust mirror not), ordered list, mirrored in Rust `FEATURE_ORDER` later.
  - [ ] 🟡 Test: `tests/test_features.py` passes for envelope CV, spectral entropy and NaN-free flat/short input; angle drift is not asserted (on synthetic data it is close: brushing 1.4–3.2°, action tremor 2.8°). Original: unit tests on `synth.py` signals: brushing has higher envelope CV and angle drift than `action_tremor`; NaN-free on flat and short input.
  - [ ] Acceptance: feature table builds from all captured NDJSON in under 10 s.

- [ ] **C2 Stage dashboard: Live view \[S after C1, C\]**
  - [ ] 1. New `LiveStage.tsx`: waveform (last 10 s), spectrum with the 3–12 Hz band shaded and a peak marker, a 64 px score with its confidence band, activity label, and a green/amber/red quality light with the reason in words.
  - [ ] 2. Side panel "Typical tracker": the naive score with a red "TREMOR" badge above a fixed threshold.
  - [ ] 3. Draw with `<canvas>` at 30 fps; no chart library needed.
  - [ ] 4. Disconnected state: "Reconnecting…" banner and the last frame dimmed, never a blank screen.
  - [ ] Test: a Playwright test feeds recorded frames through a mock WebSocket and checks the badge text for brushing and rest frames.
  - [ ] Acceptance: readable from 8 m on a projector (checked in a real room).

- [ ] **D2 Record team clips \[P, D + B, all four people\]**
  - [ ] 1. Each person: 3 × 60 s of each label, both wrists where possible, watch snug and loose.
  - [ ] 2. Vary: different toothbrushes, pen vs pencil, cup vs pot stirring.
  - [ ] 3. Write the label rules in `docs/labeling.md` (what counts as `writing`, what to do with transitions).
  - [ ] Acceptance: ≥ 4 participants × 8 labels × 3 sessions in `capture/`.

- [ ] **H1 History-aware detection and the guardian loop \[added 1 Dec\]** (see `docs/clinical-methods-and-pivot.md`)
  - [x] 1. Episodes: 3 tremor windows in 120 s above max(20, own baseline + 15); alerts opened and merged; `/v2/patients/{pid}/status`. `tests/test_monitoring.py`, passing 1 Dec.
  - [x] 2. Personal movement baseline: `/v2/patients/{pid}/calibration`, filter on watch windows, `scripts/calibrate_from_capture.py`. Tests passing 1 Dec.
  - [x] 3. Guardian verdicts with cause and notes; doctor Alert log; `/guardian` page. Checked in a headless browser 1 Dec.
  - [x] 4. Guided exam API (rest, posture, kinetic, loaded, tapping). Tests on synthetic signals passing 1 Dec.
  - [ ] 5. Guardian alert screens in the iPhone and Android apps (built; iPhone uncompiled); calibration and exam screens. Push notifications: not doing (no Apple push key or Firebase project); guardians see alerts while the app is open.
  - [ ] 6. Turn answered alerts into training labels (raw windows in the alert's time range).
  - [ ] 7. Tune episode thresholds on answered alerts; test the personal filter with held-out sessions.
  - [ ] Acceptance: in the Laptop C alert rehearsal (C6), 20 s of brushing never alerts and 40 s of imitated tremor alerts within a minute, 5 runs out of 5.

- [ ] **D2b Record look-alikes and check aliasing \[S after D2, D + B\]** (added 1 Dec; see `docs/false-positives.md`)
  - [x] 1. Look-alike tags: optional `detail` on `/v2/capture/label`, refused on tremor labels; 28 one-tap buttons in the labeller; per-look-alike report in the notebook. Tests in `test_capture.py` and `test_training_set.py`, passing 1 Dec.
  - [ ] 2. Each person records the ten priority look-alikes (60 s each), rides as a passenger only.
  - [ ] 3. Aliasing check on one watch: electric toothbrush held still and a vibrating phone, 60 s each; inspect `dominant_hz` and `tremor_rms_g`.
  - [ ] Test: the notebook's look-alike table lists every recorded look-alike for every candidate.
  - [ ] Acceptance: the winning model answers Tremor on at most 5% of each priority look-alike's windows, or the look-alikes above 5% are listed as known limits.

- [ ] **A2b High-rate accelerometer probe \[P, A\]** (added 1 Dec)
  - [ ] 1. On the Apple Watch SE 3, check `CMBatchedSensorManager.isAccelerometerSupported` (800 Hz, Series 8 and Ultra per WWDC23; needs an active workout session).
  - [ ] 2. If supported and the aliasing check shows vibration folding into 3–12 Hz: send a 25–400 Hz energy figure with each window and refuse strong-vibration windows as `motion_artefact_or_noise`.
  - [ ] Acceptance: an electric toothbrush held still is refused or answered "Not tremor" 5 runs out of 5.

### Phase 3 — H6–H10 Intelligence

- [ ] **B3 Train and evaluate the activity gate \[S after B2 + D2, B\]** — **changed 1 Dec:** the model is binary (tremor / not tremor) with a "Not sure" band, and activity labels are used only to report false-tremor rates per activity. Three candidates (rules, XGBoost, ssl-wearables) are compared in `notebooks/kineon_training_colab.ipynb`; see `Model_Training.md`. The notebook is built and ran on synthetic data; it waits for real recordings (D2).
  - [ ] 1. Classes: `rest`, `tremor` (mimic + bottle), `voluntary` subclasses (`brushing`, `writing`, `stirring`, `walking`, `other`).
  - [ ] 2. XGBoost (`max_depth` 3–4), class weights balanced.
  - [ ] 3. Leave-one-participant-out CV (4–6 folds). Never split a person's windows across train and test.
  - [ ] 4. Report per-class recall, false "tremor" rate on each voluntary class, abstention rate, and a confusion matrix. Save to `data/training/<run>/report.md`.
  - [ ] 5. Choose an abstain band on validation: if max class probability < τ, return `insufficient_data` with reason `uncertain_activity`.
  - [ ] 6. Compare with the current rules on the same windows.
  - [ ] Test: script asserts no participant ID appears in two folds; reloads the saved model in a fresh process and gets identical predictions on 20 fixed rows.
  - [ ] Acceptance (demo gate): on held-out people, brushing/writing/stirring wrongly called tremor in ≤ 5% of windows, and tremor mimic still scored in ≥ 85%. If not met, narrow the demo to the motions that pass.

- [ ] 🟡 **B4 Integrate behind the rules \[S after B3, B\]** (1 Dec, branch `training-pipeline`: steps 1–3 and the test done with fixture models; waits for a real trained model)
  - [x] 1. Built as `app/sense/model_gate.py`: loads the notebook's `.onnx` + `.meta.json` from `KINEON_MODEL` at start-up (XGBoost or ssl-wearables); checks `FEATURE_VERSION` and the feature list. Original: `app/sense/model.py` loads `tremor_gate.ubj` + `metadata.json` at start-up; checks `FEATURE_VERSION`.
  - [ ] 🟡 2. Done in `/v1/windows` for watch windows (not inside `score_window`, which stays the pure rules); not tremor → `voluntary_movement`, not sure → new reason `uncertain_activity`. `LiveFrame.activity_name` waits for C1. Original: In `score_window`, after the quality gate: run the model. Voluntary class → `insufficient_data`, reason `voluntary_movement`, plus the class name in the v2 `LiveFrame.activity_name`.
  - [x] 3. Model missing or version mismatch → fall back to today's rules, log once. Also reported by `GET /v2/model`.
  - [ ] 4. Keep `test_activity.py` passing; flip `test_known_limit_…` only when the model really fixes it, and update the `shortcut:` comment.
  - [x] Test: new `test_model_gate.py` with a tiny fixture model; fallback test with the file absent. 10 tests passing 1 Dec.
  - [ ] Acceptance: live brushing on stage shows "Brushing — not counted" 5 runs out of 5.

- [ ] **C3 Quality-light and naive logic \[P, C\]**
  - [ ] 1. Light: green = scored; amber = abstained for activity or uncertainty; red = quality gate failed (`no_motion_signal`, `motion_artefact_or_noise`, `sample_rate_too_low`).
  - [ ] 2. Naive score = tremor-band power only, no quality or activity gate ("a typical threshold tracker", not any named product).
  - [ ] 3. Hide dominant Hz when score < 10.
  - [ ] Test: unit test each reason maps to one colour.
  - [ ] Acceptance: loosening the strap turns the light red within 3 s.

- [ ] **A3 Live screens on phone and watch \[P, A\]** — Watch: big score, light, "Not enough data" text for refusals (never 0). Phone Today card shows the same verdict. Test: snapshot tests for the three light states. Acceptance: no screen ever shows a numeric zero for a refused window.
  - [ ] Watch: big score, light, "Not enough data" text for refusals (never 0).
  - [ ] Phone Today card shows the same verdict (iPhone now; Android once C3 exists).
  - [ ] Test: snapshot tests for the three light states.
  - [ ] Acceptance: no screen ever shows a numeric zero for a refused window.

- [ ] 🟡 **E1 Android: project skeleton \[P, D — see Android plan\]** — Kotlin + Compose app, OpenAPI-generated client, connects to `/v1/phone-test`. Acceptance: an emulator posts a synthetic window and shows the result.
  - [x] Kotlin + Compose app with `:core` and `:app` modules (`android/`, builds with `./gradlew assembleDebug`).
  - [x] API client. Written by hand with explicit `@SerialName`s and checked by `ContractTest`, instead of generated by `openapi-generator` (same approach as `Models.swift`).
  - [x] Connects to `/v1/phone-test`. Proved from the JVM: `LiveBackendTest.phoneTestScoresAndLandsOnTimeline` passed against a running backend on 29 Nov.
  - [ ] Acceptance: an emulator posts a synthetic window and shows the result. **Not run. Next person: do this first** (checklist in "Android status and handover").

### Phase 4 — H10–H14 Doctor view and Calm Mode

- [ ] **B5 Baseline v1 \[P, B\]**
  - [ ] 1. In `twin/baseline.py` use only `activity == "resting"` ok windows; require ≥ 30 windows over ≥ 2 days before showing "your usual", else "Still learning your usual level (n of 30)".
  - [ ] 2. Add p10/p90 band and a robust z-score (median/MAD) for the latest reading.
  - [ ] 3. Mirror in Rust `care.rs`; regenerate fixtures with `freeze_neurosense_reference.py`.
  - [ ] Test: unit tests for too-little history, outlier day, all-refused history; Rust parity test passes.
  - [ ] Acceptance: seeded patient shows a band; a fresh patient shows "Still learning".

- [ ] **C4 Doctor view polish \[S after C2, C\]** — baseline band on the history chart, dose markers, "2 h after dose" observational insight line, review queue with verdict buttons, "Illustrative data" banner on the demo patient. Test: Playwright opens `demo-patient`, checks the banner and 3 sections render. Acceptance: one screen answers "is the medicine working?" without scrolling on a 1080p projector.
  - [ ] Baseline band on the history chart.
  - [ ] Dose markers.
  - [ ] "2 h after dose" observational insight line.
  - [ ] Review queue with verdict buttons.
  - [ ] "Illustrative data" banner on the demo patient.
  - [ ] Test: Playwright opens `demo-patient`, checks the banner and 3 sections render.
  - [ ] Acceptance: one screen answers "is the medicine working?" without scrolling on a 1080p projector.

- [ ] **A4 Calm Mode end to end \[S after D1, A\]**
  - [ ] 1. When `/v1/patients/{id}/calm/evaluate` returns `trigger`, the Watch plays the breathing haptic (one tap in, two out).
  - [ ] 2. The phone plays the cached Kannada audio; falls back to haptics alone on 503.
  - [ ] 3. After 2 minutes send `/calm/outcome` with the before and after score.
  - [ ] Test: manual trigger works in airplane mode.
  - [ ] Acceptance: on stage, Calm starts within 3 s of the trigger.

- [ ] **D3 Report v2 \[P, D\]** — one-page PDF: header, baseline band chart, dose timeline, abstention summary ("132 windows not scored: 80 movement, 52 loose watch"), disclaimer, and a QR code to `/verify/<digest>`. Test: `test_report_export.py` extended to decode the QR and match the digest. Acceptance: a printed copy scans on a phone.
  - [ ] One-page PDF: header, baseline band chart, dose timeline.
  - [ ] Abstention summary ("132 windows not scored: 80 movement, 52 loose watch") and disclaimer.
  - [ ] QR code to `/verify/<digest>`.
  - [ ] Test: `test_report_export.py` extended to decode the QR and match the digest.
  - [ ] Acceptance: a printed copy scans on a phone.

- [ ] 🟡 **E2 Android phone test \[S after E1, D\]** — 30 s accelerometer capture, `/v1/phone-test`, result screen with light and refusal text. Test: instrumented test with a fake sensor feed. Acceptance: real Android phone, three runs: still → low score; shaking at 5 Hz → scored; phone on table → "Not enough data".
  - [x] 30 s accelerometer capture (`PhoneMotionSource.kt`, `SensorManager` at 20 000 µs, m/s² ÷ 9.80665 → g; rate measured from timestamps; recordings under 45 Hz refused).
  - [x] Posts to `/v1/phone-test` and shows the score or "Not enough data" with the reason in words, never 0 (`PhoneTestScreen.kt`; logic covered by `PhoneTestTest`, 7 tests).
  - [ ] Quality light (green/amber/red) on the result. Waits for C3, which defines the colours.
  - [ ] Test: instrumented test with a fake sensor feed. Not written (needs an emulator or device to run).
  - [ ] Acceptance: real Android phone, three runs (still → low score; shaking at 5 Hz → scored; phone on table → "Not enough data"). Not run.

### Phase 5 — H14–H18 Replay, trust, deploy

- [ ] **B6 PADS replay \[P, B\]**
  - [ ] 1. `scripts/build_replay.py` picks 3 PD recordings with a clear tremor and 1 healthy control, resamples 100 → 50 Hz with an anti-alias filter, and saves them as fixtures.
  - [ ] 2. `POST /v2/replay/{fixture}` streams them through the same `/v2/frames` pipeline at real time.
  - [ ] 3. Dashboard "Replay patient" button shows a "Real patient data · PADS (PhysioNet), CC BY-NC-SA 4.0" ribbon.
  - [ ] Test: replayed PD file gives a scored peak in 4–6 Hz; control stays low.
  - [ ] Acceptance: the replay works with the Wi-Fi off.

- [ ] **C5 Verify page and tamper demo \[P, C\]** — public `/verify` page: drop a file, it is hashed in the browser, then `GET /v1/verify/{digest}`. Ship a `tampered.pdf` (one number changed) for the stage. Test: Playwright uploads both files: original "Issued by Kineon", edited "Not issued". Acceptance: works on a judge's phone via the QR.
  - [ ] Public `/verify` page: drop a file, hash it in the browser, then `GET /v1/verify/{digest}`.
  - [ ] Ship a `tampered.pdf` (one number changed) for the stage.
  - [ ] Test: Playwright uploads both files: original "Issued by Kineon", edited "Not issued".
  - [ ] Acceptance: works on a judge's phone via the QR.

- [ ] **C6 Deploy with a fallback \[P, C\]**
  - [ ] 1. `backend/Dockerfile` and `docker-compose.yml` (backend + built dashboard behind Caddy with HTTPS).
  - [ ] 2. AWS: one EC2 or Lightsail instance in `ap-south-1`, or ECS Fargate; SQLite on an EBS volume is fine for the demo.
  - [ ] 3. A single `KINEON_SERVER` setting on phone, Watch, Android and dashboard; a one-tap "Use laptop" switch to `http://<laptop-ip>:8000` over your hotspot.
  - [ ] Test: kill the AWS instance mid-run; switch; the demo continues within 15 s.
  - [ ] Acceptance: both paths rehearsed twice.

- [ ] **C7 Minimum auth hardening \[P, C\]** — require `X-Patient-Device-Key` on all `/v1/patients/{id}/*` writes for non-illustrative patients; rate-limit link-code attempts (5 per link, 20 per IP per hour); log the doctor name with each export. Test: new tests for 401 and 429. Acceptance: README "Known limits" updated honestly.
  - [ ] Require `X-Patient-Device-Key` on all `/v1/patients/{id}/*` writes for non-illustrative patients.
  - [ ] Rate-limit link-code attempts (5 per link, 20 per IP per hour).
  - [ ] Log the doctor name with each export.
  - [ ] Test: new tests for 401 and 429.
  - [ ] Acceptance: README "Known limits" updated honestly.

- [ ] **A5 Phone-only 30 s test polish \[P, A\]** — guided countdown, hold-steady instructions in en/hi/kn, result with the light. Acceptance: a non-team person completes it unaided.
  - [ ] Guided countdown.
  - [ ] Hold-steady instructions in en/hi/kn.
  - [ ] Result with the quality light.
  - [ ] Same polish on the Android phone test (`PhoneTestScreen.kt`).
  - [ ] Test: screenshot check of each phase (ready, recording, result, refusal).
  - [ ] Acceptance: a non-team person completes it unaided.

- [ ] **D4 Slides and storyboard \[P, D\]** — update the deck with real screenshots, the real evaluation numbers from B3, and the architecture diagram from this doc.
  - [ ] Update the deck with real screenshots.
  - [ ] Add the real evaluation numbers from B3, with N.
  - [ ] Add the architecture diagram from this doc.
  - [ ] Acceptance: every number on a slide traces to a report file or test output.

### Phase 6 — H18–H21 Integration freeze (sequential, everyone)

- [ ] 1. **Feature freeze at H18.** Only demo-path bugs from now.
- [ ] 2. Run the full demo script on the stage setup three times; log every glitch with its act and time.
- [ ] 3. Fix in priority order: anything that shows a wrong number → anything that freezes → cosmetic.
- [ ] 4. Record a clean screen + camera video of a perfect run (backup).
- [ ] 5. Tag `v-hackday` in git; CI green.

- [ ] Acceptance: 3 consecutive clean runs.

### Phase 7 — H21–H24 Rehearsal (sequential, everyone)

- [ ] 1. Five or more timed rehearsals, each under 4:00, one presenter, one driver.
- [ ] 2. Each rehearsal includes one forced failure (Wi-Fi off, Watch app killed) and the recovery line.
- [ ] 3. Q&A drill: 10 hard questions, 20 s answers.
- [ ] 4. Charge everything to 100%; Do Not Disturb on; start the workout session 2 min before going on.

- [ ] Acceptance (the brief's "done" test): the core acts run end to end five times in a row.

### Phase 8 — H24–H48 Stretch (only after Phase 7 passes; top-down)

| Priority | Task | Owner | Effort | Depends on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Post-quantum signed reports: ML-DSA via CryptoKit on iOS 26 alongside Ed25519 | A + C | \~4 h | D3, C5 | Not started |
| 2 | "Try to fool it": stronger model on 10+ new people, then offer it in Q&A | B | \~6 h | B4 | Not started |
| 3 | Consent screen in Hindi/Kannada: choose purposes, one-tap withdrawal, audit view | A + D | \~2 h | — | Not started |
| 4 | AWS hardening: ECS, S3 Object Lock for exports, CloudWatch alarm | C | \~3 h | C6 | Not started |
| 5 | Wear OS tile streaming 1 s frames | D | \~4 h | E2 | Not started |
| 6 | Calm learning loop: "breathing helped 3 of your last 4 episodes" | B | \~2 h | A4 | Not started |
| 7 | Apple Watch Mirroring on the projector; second UI polish round | A | \~2 h | — | Not started |
| 8 | Wire Rust NeuroSense into the backend via PyO3 (shows the native engine is real) | B | \~4 h | B4 | Not started |

- [ ] 1. Post-quantum signed reports
- [ ] 2. "Try to fool it" model
- [ ] 3. Consent screen in Hindi/Kannada
- [ ] 4. AWS hardening
- [ ] 5. Wear OS tile streaming 1 s frames
- [ ] 6. Calm learning loop
- [ ] 7. Apple Watch Mirroring and UI polish
- [ ] 8. Rust NeuroSense via PyO3

## Android app plan

Build Android as a native Kotlin + Jetpack Compose port of the iPhone app, against the same `contracts/openapi.json`. Ship the phone-only test in the 24 h; full parity and Wear OS come after. A SwiftUI file cannot be converted to Compose automatically, but the screen structure, models and rules map one to one.

**Why native Kotlin, not Flutter or React Native:** the sensor path (`SensorManager` at a fixed rate, a foreground service) needs native control. Generated Kotlin models keep the contract rule. A Wear OS app later reuses the same Kotlin module.

**Mapping from iOS**

| iOS (`ios/`) | Android (`android/`) | Notes | Status (29 Nov) |
| --- | --- | --- | --- |
| `TremorKit` Swift package | `:core` Kotlin module | Models generated with `openapi-generator` (kotlin, kotlinx.serialization) | Done. Models hand-written + `ContractTest` instead of generated |
| `APIClient.swift` | `ApiClient.kt` (Ktor or Retrofit + OkHttp) | Same headers: `X-Patient-Device-Key` | Done (OkHttp). `ApiClientTest` + `LiveBackendTest` pass |
| `WindowBuffer` / `WindowSampler` | `WindowBuffer.kt` | 50 Hz, 10 s, in g (divide m/s² by 9.80665) | Done, tested |
| `Outbox.swift` | Room table + WorkManager retry | Never drop readings silently | Partly: JSON-file `Outbox` (same rules as Swift, tested). No Room, no WorkManager: retries every 30 s only while the app is open |
| `ScoreText.swift` | `ScoreText.kt` | Refused window always reads "Not enough data" | Done as `ScoreDisplay.kt`, tested |
| `PhoneMotionSource` / `PhoneTest` | `PhoneMotionSource.kt` with `SensorManager`, `SENSOR_DELAY` 20 000 µs | Check real rate; reject under 45 Hz | Written. `PhoneTest` tested; the sensor itself not run on a device |
| `TodayView`, `HistoryView`, `DoseLogView`, `MedicalView`, `AccountView` | Compose screens of the same names | Bottom navigation, same tab order | Written (`TodayScreen`, `HistoryScreen`, `DoseLogSheet`, `MedicalScreens`, `AccountScreen`, plus Login, Onboarding, PhoneTest). Never displayed |
| `TremorTrackWatch` | `:wear` module (Wear OS, Health Services, stretch) | Phase 8, priority 5 | Not started |

**Steps**

- [ ] 🟡 1. **E1 Skeleton \[P with B3/C3, D\]:** Android Studio project, `minSdk 26`, modules `:app`, `:core`. Gradle task that regenerates models from `contracts/openapi.json`. CI job runs `./gradlew test lint`.
  - [x] Gradle project, `minSdk 26`, `compileSdk 36`, modules `:app` and `:core` (AGP 9.0.1, Kotlin 2.2.10, Gradle 9.1 wrapper).
  - [x] Models kept in step with `contracts/openapi.json`. Done by `ContractTest` (E1b) instead of a generator task; decided 29 Nov to match the iOS approach.
  - [ ] CI job runs `./gradlew test lint`. Not done: the repo has no CI yet (P0.4).
  - [ ] Opens and runs from Android Studio on an emulator. **Not checked.**
- [x] 2. **E1b Contract test \[S after E1\]:** a JUnit test that reads `openapi.json` and checks every `@SerialName` matches the schema, like `ContractTests.swift`.
  - [x] `ContractTest.modelKeysMatchContract`: 17 schemas, including `MedicalRecord` and `LinkApprove`, which the Swift test does not cover.
  - [x] `ContractTest.enumsMatchContract`: activity, status, lang, dose tags, source.
- [ ] 🟡 3. **E2 Phone test \[S after E1\]:** capture, post to `/v1/phone-test`, result screen. Mark synthetic input "Simulated signal".
  - [x] Capture, post and result screen written. `PhoneTest` logic tested (full run, refusal wording, early end, sensor pause, server error, slow sensor, cancel).
  - [x] Synthetic input on emulators, with "Simulated signal" shown on the test screen and the live card.
  - [ ] Seen working on an emulator. **Not checked.**
  - [ ] Three real-phone runs (see Phase 4, E2). Not done.
- [ ] 🟡 4. **E3 Today and history \[S after E2\]:** timeline, baseline card, dose log, Outbox.
  - [x] Summary tab: latest reading ring, "your usual", 24 h trend, week-against-week card, today's doses and next scheduled dose.
  - [x] Tremor tab: live recording (waveform, Hz, mg, 10 s windows scored and added to history), D/W/M history chart, "after a dose" and "time of day" bars, medication list, PDF/PNG export.
  - [x] Dose log sheet with medicine quick picks, date/time and tags; queued when offline.
  - [x] Outbox (JSON file, same rules as Swift) and an offline history cache per server and patient.
  - [ ] Background retry with WorkManager. Not done; retries only while the app is open.
  - [ ] Seen working on an emulator. **Not checked.**
- [ ] 🟡 5. **E4 Doctor sharing \[S after E3, stretch\]:** enter the 6-digit code, approve, revoke.
  - [x] Enter code, approve (with optional medical record), send updated record, stop sharing. Request shapes tested in `ApiClientTest.linkRoutesSendThePatientSecret`.
  - [ ] Full flow with a real doctor code from the dashboard. Not run.
- [ ] 6. **E5 Wear OS \[stretch\]:** foreground service with Health Services `ExerciseClient` to keep sensors alive; sends 1 s frames via the Data Layer API to the phone.
  - [ ] Not started. `WindowSampler` is already ported in `:core` for its all-day recorder.

**Tests:** unit tests for unit conversion, window slicing and refusal text; an instrumented test with a fake `SensorEventListener`; manual run on two real phones (one budget phone, since many Indian users have one). Record the measured sample rate for each.

- [ ] Unit test for unit conversion (m/s² → g). Not written: the conversion sits in `PhoneMotionSource`, which needs Android classes. Move it into a pure function and test it.
- [x] Unit tests for window slicing: `TremorKitTest` (measured rate, gap drop, flush, sampler).
- [x] Unit tests for refusal text: `TremorKitTest.refusalNeverShowsZero`, `decodesScoreAndRefusal`, `PhoneTestTest.refusalUsesPhoneWording`.
- [x] API client against a fake server: `ApiClientTest` (6 tests: paths, headers, bodies, 404/503/422 mapping, unreachable server).
- [x] Live backend: `LiveBackendTest`, 6 tests, all passed against a local backend on 29 Nov.
- [x] App logic: `AppLogicTest` (sign-in checks, patient ID slug, medical record mapping, next dose, Hz detection, high-pass, median).
- [ ] Instrumented test with a fake `SensorEventListener`. Not written.
- [ ] Manual run on two real phones (one budget), with the measured sample rate recorded. Not done.

### Android status and handover

**State on 29 Nov 2026:** code complete for E1–E4 except the items unticked above. Verified only by `./gradlew test assembleDebug lintDebug` (51 JVM tests pass, 6 live tests skip without `KINEON_LIVE_URL`, 0 lint errors) and by the live tests run once against a local backend. **Not verified on any emulator or phone.**

**Remark for the next person:** test on an emulator (or a phone) **before** building any further Android feature. Untested UI tends to have layout or crash bugs that are cheaper to fix now than after more screens depend on it. Work through this checklist and tick each box with the device and date:

- [ ] Start the backend: `cd backend && uv run python -m app.store.seed && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- [ ] Open `android/` in Android Studio, create an emulator (API 34+), run the `app` configuration. App launches without a crash.
- [ ] Sign in with a name and email; the Setup screen appears.
- [ ] Server `http://10.0.2.2:8000` (emulator) → "Test Connection" shows a green tick.
- [ ] Patient ID `demo-patient` → Done. Summary shows readings and the "Illustrative data" note; Tremor tab history chart draws for D, W and M.
- [ ] Change to a new patient ID. 30-second test runs with "Simulated signal" shown, counts down, and shows a score.
- [ ] Tremor tab: Start Live Recording → waveform moves, a score chip appears every 10 s; Stop; the recording is shaded on the history chart.
- [ ] Export → PDF Report and Chart Image both open the share sheet; the files look right.
- [ ] Log a dose; it appears on Summary and in the Medication list.
- [ ] Stop the backend, log a dose → "Saved. It will upload…"; restart the backend → the queue count drops to 0 within 30 s.
- [ ] Medical Details: add, edit, save, reopen the app; the details are still there.
- [ ] Rotate the screen and switch dark mode; nothing breaks or overlaps.
- [ ] Live sharing: request a code in the dashboard, approve it in Account, confirm in the dashboard, then stop sharing.
- [ ] Record any bug as an issue; fix crashes and wrong numbers first.
- [ ] Then on a real phone: the three E2 runs, plus the measured sample rate in the device log.

**Risks:** budget phones may not deliver a steady 50 Hz; Android battery optimisation kills background sensors (use a foreground service with a notification); permission `HIGH_SAMPLING_RATE_SENSORS` is needed above 200 Hz only, not at 50 Hz.

## Professional UI/UX system

One design language across Watch, iPhone, Android and the dashboard: calm clinical teal, big numbers, and status that never relies on colour alone. Define it once (task **UI0**, owner D with A, H0–H2) and every stream uses the same tokens.

**Tokens (shared JSON in `design/tokens.json`, exported to CSS variables, Swift and Compose)**

| Token | Value | Use |
| --- | --- | --- |
| Primary | Teal `#0F766E` (dark mode `#2DD4BF`) | Brand, primary buttons |
| Good / scored | `#15803D` + check icon | Quality light green |
| Caution / abstained | `#B45309` + pause icon | Amber: activity or uncertain |
| Critical / bad signal | `#B91C1C` + cross icon | Red: quality gate failed |
| Naive tracker | Neutral grey panel, red "TREMOR" badge | Comparison only |
| Type | Inter (web), SF Pro (iOS), Roboto/Inter (Android); Noto Sans Devanagari and Kannada | Indic scripts render in-app and in PDF |
| Sizes | Body 16, label 13, stage score 64–96 px | Readable from 8 m |
| Radius / spacing | 12 px cards, 8 px grid | All platforms |

**Rules**

- [ ] A refused window always shows the reason in words, never 0 and never an empty chart.
- [ ] Every status has colour + icon + text (colour-blind safe). Check contrast ≥ 4.5:1.
- [ ] Every illustrative or replayed screen carries a ribbon: "Illustrative data" or "Real patient data · PADS".
- [ ] Every report and insight ends with "Tracking report, not a diagnosis."
- [ ] Large touch targets (≥ 48 px) and Dynamic Type / font scaling for older users with tremor.
- [ ] Language switch (EN / हिन्दी / ಕನ್ನಡ) visible on the first screen, not buried in settings.

**Screens to polish, in order of judge visibility**

- [ ] 1. Dashboard Live stage view (projector, dark mode).
- [ ] 2. Doctor 14-day view and the PDF report.
- [ ] 3. Watch live screen and Calm screen.
- [ ] 4. Phone Today screen and the 30 s phone test.
- [ ] 5. Verify page (seen on a judge's phone).
- [ ] 6. Android phone test.

**Dashboard implementation:** keep React + Vite. Add Tailwind CSS and shadcn/ui-style components for cards, tabs and buttons; keep the canvas live charts hand-drawn for 30 fps. Add loading skeletons, an offline banner and an error card with a retry button.

- [ ] Tailwind CSS and shadcn/ui-style cards, tabs and buttons.
- [ ] Loading skeletons, offline banner, and an error card with a retry button.
- [ ] Dark stage mode for the projector.

**UI tests:** Playwright screenshots of the 5 web screens at 1920×1080 and 390×844; Xcode snapshot tests for the 3 light states; one usability check with a non-team person over 50 on the phone test.

- [ ] Playwright screenshots of the 5 web screens at 1920×1080 and 390×844.
- [ ] Xcode snapshot tests for the 3 light states.
- [ ] Android screenshot or Compose UI tests for the same 3 light states (needs an emulator).
- [ ] Usability check with a non-team person over 50 on the phone test (iPhone and Android).

First move: lay out the Live stage view and Watch screen as mock-ups before coding (H0–H2), so A and C build to the same picture.

## AI/ML model plan

Today the scorer is fully rule-based: no model is trained, no artifact exists, and the Rust model hook returns `model_unavailable`. The defensible upgrade is a small XGBoost **activity gate** in front of the existing intensity score, not a model that replaces it.

**Answers to the audit questions**

| Question | Answer from the code |
| --- | --- |
| Rule-based? | Yes. `score.py` `_classify` uses spectral concentration ≥ 0.5 and drift ≤ 0.7 Hz |
| XGBoost trained / artifact? | No / no |
| Integrated in Python or Rust? | No. Rust has a `ClassifierRequest::Model` stub |
| Confidence calibrated? | No. The band is ±2 SD of three sub-window scores; the 0–100 map is `100(1−e^(−rms/0.15))`, uncalibrated |
| Participant-level splits? | Designed in `Model_Training.md` (`StratifiedGroupKFold`); not yet run |
| Leakage? | None measured, because no evaluation exists. PADS task labels are not window labels, so a PD-vs-healthy score would not show tremor accuracy |
| Hard negatives? | Partly. Synthetic walking, writing and most brushing are withheld; regular brushing passes (probe: 69.2) |
| Abstention preserved? | Yes, and it must stay: refusals return `insufficient_data` with a reason |
| Baseline correct? | Simple and correct as written; not activity-aware, no minimum history |
| Supports the story? | Quality gate and abstention: yes. "Brushing — not counted": not yet |

**Pipeline (hack day)**

1. **Data:** team captures (B1, D2) are the training set: ≥ 4 people × 8 labels × 3 min. PADS is used only for replay and a sanity check, never as window labels.
2. **Features:** `features.py` v2, shared by training, server and (later) Rust and Core ML.
3. **Model:** XGBoost, depth 3–4, 200–500 trees with early stopping on the inner fold.
4. **Evaluation:** leave-one-participant-out. Metrics: per-class recall, false-tremor rate per voluntary activity, abstention rate and tremor coverage. Bootstrap confidence intervals by resampling participants, not windows.
5. **Calibration:** isotonic or Platt on out-of-fold predictions; plot a reliability curve. Only call it "confidence" if the curve is close to diagonal.
6. **Decision rule:** voluntary class with p ≥ τ → withhold; max p < τ\_low → `uncertain_activity`; else pass to the existing scorer.
7. **Artifact:** `tremor_gate.ubj`, `metadata.json` (features, version, seed, package versions, git SHA), `report.md`.

**What to put on the slide:** "Evaluated on N held-out people, never seen in training." Then the false-tremor rate on brushing/writing/stirring, the tremor coverage and the abstention rate, with N and confidence intervals. Never quote PADS PD-vs-healthy accuracy as tremor detection.

**Honest limits to say aloud:** four to six young healthy people with mimicked tremor; no patients; no clinician ratings; score uncalibrated against UPDRS. That is why the startup plan starts with a clinic pilot.

**After the hackathon:** collect labelled patient data in a pilot clinic (ethics approval), add clinician ratings, calibrate the 0–100 scale against MDS-UPDRS tremor items, try a 1D CNN on raw signals, export to Core ML or ONNX for on-watch inference, and port the gate into Rust so every platform scores identically.

## QA and test matrix

Every level of testing runs in CI except device and stage tests, which are logged by hand in a shared sheet with date, device, build and result.

| Level | What | Tool | Where | Gate |
| --- | --- | --- | --- | --- |
| Unit | Scorer, features, model gate, baseline, calm, signing, consent | pytest | CI | Every PR |
| Parity | Python vs Rust on fixtures (±0.1 score, ±0.01 Hz) | cargo test | CI | Every PR touching `sense/` or `core/` |
| Contract | OpenAPI vs Swift `CodingKeys` and Kotlin `@SerialName`; v1 freeze | `test_contract_reference.py`, `ContractTests`, JUnit | CI (macOS runner for Swift) | Every schema change |
| API | Routes, auth 401/403/429, WebSocket order and close codes | pytest + `TestClient` | CI | Every PR |
| ML | No participant leak across folds; reload gives identical predictions; metrics report generated | pytest on the training script | CI on fixture data | Before any model ships |
| Web UI | Live stage, doctor view, verify page | Playwright | CI | Before H18 freeze |
| Mobile | TremorKit logic, refusal text, Outbox | `swift test`, `./gradlew test` | CI | Every PR |
| Device | Sample rate, latency, drop rate, battery per 30 min | Manual + logs | Real Watch, iPhone, 2 Android phones | P0.2, A2, E2 |
| Offline | Airplane mode 10 min, then reconnect: no lost windows, no duplicates | Manual | Devices | Before H18 |
| Security | Cross-patient read, missing token, revoked link mid-stream, replayed upload id | pytest | CI | C7 |
| Stage | Full 4-minute script incl. one forced failure | Stopwatch + checklist | Demo room or similar | 5 clean runs |

**Demo-critical acceptance tests (must all pass at H21)**

- [ ] Rest: score < 15, green, within 10 s of putting the hand down.
- [ ] 5 Hz mimic: peak 4.5–5.5 Hz on the spectrum, score rises, green.
- [ ] Bottle hold 45 s: peak 8–12 Hz, scored.
- [ ] Brushing, writing, stirring: amber "… — not counted" while the naive panel shows "TREMOR", in 5 of 5 tries each.
- [ ] Loose strap or watch on table: red within 3 s, reason in words, no number.
- [ ] Calm Mode: haptics + Kannada audio within 3 s of trigger, works offline.
- [ ] Replay: PADS PD file scores a tremor peak; ribbon shows source and licence.
- [ ] Doctor view: illustrative banner, baseline band, doses, review queue.
- [ ] Export PDF, scan QR: "Issued"; tampered copy: "Not issued".
- [ ] Hindi or Kannada weekly summary plays.
- [ ] AWS off → laptop fallback in under 15 s.
- [ ] Android phone test: three expected outcomes. (App written; never run on a device yet. See "Android status and handover".)

## Demo runbook and backups

The script stays as in your Live Demo Plan sheet. This table adds the code each act depends on, so you know which task must be green before you rehearse it.

| Time | Act | Depends on tasks | If it fails, say / do |
| --- | --- | --- | --- |
| 0:00 | Hook | A1, C2 | Switch to the backup video |
| 0:20 | Rest | A2, C1, C2, C3 | "Live link dropped, switching to the laptop" (C6 switch) |
| 0:40 | Tremor mimic + bottle | A2, C2 | Replay a recorded team clip through B6 |
| 1:10 | Calm Mode | A4, D1 | Trigger manually from the phone; haptics only |
| 1:30 | The trick | B3, B4, C2, C3 | Show the recorded clip; never force a live retry twice |
| 2:10 | Honesty | C3 | Put the watch on the table instead of loosening |
| 2:30 | Real patient | B6 | Second iPhone / laptop has the replay offline |
| 2:50 | Doctor view | C4, B5 | Screenshots in the deck |
| 3:15 | Trust + export | D3, C5 | Show the pre-printed PDF and the tampered copy |
| 3:40 | Voice | D1 | Play the mp3 from the laptop |
| 3:55 | Close | — | The moat line |

**Stage kit checklist**

- [ ] Mac with Xcode, charger; Watch + iPhone at 100%, paired, app installed in the last 7 days.
- [ ] Second iPhone and an Android phone with the app.
- [ ] Personal hotspot; laptop backend running; AWS running; switch tested.
- [ ] HDMI/USB-C adapters; projector tested in dark mode.
- [ ] Toothbrush, pen and paper, cup and spoon, 1 L bottle of water.
- [ ] Printed PDF + tampered PDF; QR tested on two phones.
- [ ] Backup video on laptop and a USB stick.
- [ ] Do Not Disturb on all devices; workout session started 2 min before.

**Roles on stage:** presenter (story, wears the watch), driver (dashboard and switches), backup (second phone, video), Q&A lead (ML and regulation answers).

## Optional future explorations

All of these are OPTIONAL: none is needed to win the hackathon, and none should start before Phase 7 passes. They are what to say when judges ask "what next?".

| Area | Option | Value | Effort |
| --- | --- | --- | --- |
| ML | 1D CNN / TCN on raw accel + gyro; compare against XGBoost on the same folds | Better separation of rhythmic voluntary motion | Weeks |
| ML | On-watch inference via Core ML (coremltools) and TFLite on Wear OS | Works offline, less battery spent on radio | Days |
| ML | Calibrate 0–100 against MDS-UPDRS tremor items in a pilot | A clinically meaningful scale | Months, needs clinic |
| ML | Conformal prediction for score intervals | Coverage-guaranteed confidence bands | Days |
| NeuroTwin | Time-of-day baselines and observational dose-response curves | "Your tremor is usually lowest 1–3 h after the morning dose" | Days |
| NeuroLearn | Active learning: clinicians label only the most uncertain windows | Cheaper labels, faster model gains | Weeks |
| Federated | Federated learning with secure aggregation across clinics | Data never leaves the hospital | Months |
| Tests | Spiral drawing and finger tapping on the phone | Extra validated motor measures | Days |
| Integration | FHIR reports into ABDM via its consent manager | Fits India's health stack | Months, route unconfirmed |
| Security | OIDC sign-in, PostgreSQL, per-clinician grants (already designed in `docs/backend-v2-foundation.md`) | Production-grade access control | Weeks |
| Security | KMS/HSM signing key; ML-DSA post-quantum signatures | Pitch as "quantum-safe", not "quantum-powered" | Days |
| Platform | Wear OS, Fitbit or Galaxy Watch support | Reach beyond Apple | Weeks |
| Hardware | TremorStrap pod for an analog-watch strap; smart kada | Low-cost Indian device | 18–36 months |
| Caregiver | Family app with weekly summaries and alerts | Pays for the family premium | Weeks |
| Voice | Tamil and Telugu; voice-first navigation | Wider India reach | Days per language |
| Agentic | An MCP server exposing a patient's consented timeline to a clinician's assistant | Fits the hackathon's MCP-agent track theme | Days |

Skip: blockchain, tokens, quantum ML. Your own startup brief already notes they add nothing here.

## Definition of done

Kineon is competition-ready when every box below is ticked and evidenced by a passing test, a log row or a video.

- [ ] Organisers' written answer on pre-built code is saved (P0.1).
- [ ] CI green: pytest, cargo, dashboard build/lint/Playwright, `swift test`, `./gradlew test`. (`./gradlew test` passes locally, 51 tests; no CI exists yet.)
- [ ] Device log shows iPhone, Watch and Android runs with measured sample rate and latency.
- [ ] Activity gate report: held-out people, false-tremor rate on brushing/writing/stirring ≤ 5%, tremor coverage ≥ 85%.
- [ ] Live latency p95 < 1.5 s on the hotspot.
- [ ] All 12 demo-critical acceptance tests pass.
- [ ] Five consecutive clean rehearsals under 4:00.
- [ ] Backup video, offline replay phone and laptop fallback all tested.
- [ ] README "Status" and "Known limits" match reality; every illustrative screen labelled; PADS cited.
- [ ] Slides carry real screenshots and real numbers with N.
