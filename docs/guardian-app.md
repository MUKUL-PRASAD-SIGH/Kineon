# Guardian app and emergencies

The guardian app is for the person who looks after a patient. It shows the patient's watch readings live, and raises an **emergency** with the patient's location when tremor goes on for about a minute. The patient can call it a **false alarm**, so the guardian is not frightened for nothing. Kineon tracks tremor and never diagnoses.

The iPhone version is a separate app, **Kineon Guardian** (`ios/KineonGuardian/`, Xcode scheme `KineonGuardian`). This page is the spec for the Android version: the backend does all the deciding, so a client is three screens, one poll and a few strings.

**Android status (2 Dec 2026):** the models, `GuardianWatch` and `GuardianText` are ported to `android/core` (`Models.kt`, `Guardian.kt`, tests in `GuardianTest.kt` with the same expected text, and an iPhone-patient-to-Android-guardian relay in `LiveBackendTest`). The guardian home shows a **Live from the watch** card (`ui/ServerCards.kt`, `GuardianLiveCard`): the 5 s poll, the newest reading and model line, a SIMULATED badge, an open emergency with Open in Maps, Call emergency services and the guardian's answer, and one notification per emergency and per all clear. Not done yet: the History and Info tabs, the hour chart, and a foreground service for alerts with the app closed. Every rule and string below already exists in Swift; the **Android port** column says where.

## How data gets to the guardian

```
watch ──WatchConnectivity──▶ patient's iPhone ──POST /v1/windows──▶ backend ──GET /v2/patients/{pid}/live (every 5 s)──▶ guardian app
                                   │                                    │
                                   └─POST /v2/patients/{pid}/location─▶ │ (only if the patient turned sharing on)
```

- The patient's phone must send readings to the server. With **Score on this iPhone** on, readings stay on the phone and the guardian sees nothing (the patient's Account tab says so).
- The patient signs in to the server in Kineon, Account, Guardian alerts, and makes a one-time **invite code** (8 characters, 24 hours). The guardian enters it once.

## The emergency rule (backend `app/main.py`, `_watch_emergency`)

| Rule | Value | Where |
| --- | --- | --- |
| Opens on | 3 tremor-like watch windows within 60 s, the same rule as `MonitorStatus.concern` (`history.find_concern`) | `_watch_emergency` |
| Tremor-like | scored at or above the person's bar (`max(10, own usual + 15)`), or the model was *not sure* | `history.tremor_like` |
| Extends | each further tremor-like window while open (`tremor_windows`, `last_seen_at`, `peak_score`, `dominant_hz`) | |
| Ends by itself | no tremor-like window for 10 minutes: `state = ended`, `resolved_by = timeout` | `EMERGENCY_QUIET_END_S` |
| Personal bar | the rule gets a day of history, so a window counts only above the person's usual (usual + 15, at least 10): chronic tremor at its usual level is not an emergency | `EMERGENCY_HISTORY_S` |
| Backlog | each window is judged at its own time; windows more than 5 minutes old when they arrive (an upload after being offline) never open or extend one | `EMERGENCY_STALE_S` |
| Quiet after an answer | no new emergency for 10 minutes after a false alarm or a guardian's answer | `EMERGENCY_COOLDOWN_S` |
| Location | shown only while open, and only if shared in the last 30 minutes | `LOCATION_MAX_AGE_S` |
| Simulated | the watch's Simulate page, posted as `simulated-<patient id>`, opens an emergency with `simulated: true`. Its windows are kept in memory only, never stored, captured for training or used for the baseline | `SIMULATED_PREFIX` |

All the numbers are `shortcut:` choices for a demo; they are not tuned on patients.

## API (all need `Authorization: Bearer <token>` from `/v2/auth/login` or `/v2/auth/register`)

| Who | Route | Body / answer |
| --- | --- | --- |
| guardian | `POST /v2/auth/register` | `{"email", "password", "role": "guardian"}` → `AuthSession` |
| guardian | `POST /v2/guardian/links` | `{"code": "ABCD1234"}` → `Account` with `patients: [pid]` |
| guardian, patient | `GET /v2/patients/{pid}/live` | → `GuardianLive`, the one poll (below) |
| guardian, patient | `GET /v2/patients/{pid}/readings?hours=6` | → `[TimelinePoint]`, watch windows of the last hours (at most 24), oldest first, never simulated |
| guardian, patient | `GET /v2/patients/{pid}/emergencies` | → `[Emergency]`, newest first |
| guardian | `POST /v2/emergencies/{id}/answer` | `{"verdict": "confirmed" \| "false_alarm", "note"?}` → `Emergency` |
| patient | `POST /v2/emergencies/{id}/false-alarm` | `{"reason"?: "brushing teeth"}` → `Emergency` (403 for anyone else, 409 once closed) |
| patient | `POST /v2/patients/{pid}/location` | `{"latitude", "longitude", "accuracy_m"?, "at"}` → 204 |
| anyone | `GET /v2/model` | connection check for the "Test connection" button |

`GuardianLive`:

```json
{
  "patient_id": "aniket",
  "state": "quiet | watching | emergency",
  "reading": {"at": "...", "result": {"status": "ok", "tremor_score": 53.0, "dominant_hz": 5.0, ...}},
  "reading_simulated": false,
  "decision": {"decision": "tremor", "probability": 0.999, "rules_score": 53.0, ...},
  "emergency": {"id": "...", "simulated": false, "state": "open", "started_at": "...", "last_seen_at": "...",
                "tremor_windows": 4, "peak_score": 53.0, "dominant_hz": 5.0,
                "location": {"latitude": 12.97, "longitude": 77.59, "accuracy_m": 15, "at": "..."},
                "resolved_by": null, "reason": null, "note": null, "resolved_at": null},
  "watch_seen_at": "..."
}
```

- `state`: **emergency** when one is open; **watching** when a tremor-like window arrived in the last minute but not enough for an emergency; otherwise **quiet**.
- `emergency`: the open one, else the latest one resolved in the last 30 minutes, so the screen can say "All clear" and why.
- `reading`: the newest watch window, real or simulated (`reading_simulated`). A refused window has `status: insufficient_data` and a `reason`, and must be shown as "Not counted", never as zero.

The exact schemas are in `contracts/openapi.json` (`GuardianLive`, `Emergency`, `PatientLocation`, `FalseAlarm`, `EmergencyAnswer`).

## Client logic to port (TremorKit `Guardian.swift`, tests in `GuardianTests.swift`)

| Swift (iOS) | What it does | Android port |
| --- | --- | --- |
| `PatientLocation`, `Emergency`, `GuardianLive`, `FalseAlarm`, `EmergencyAnswer` | wire models with explicit keys | `@Serializable` classes in `core/Models.kt`, add to `contractModels` for `ContractTest` |
| `APIClient.guardianLive`, `emergencies`, `answerEmergency`, `falseAlarm`, `shareLocation`, `checkReachable` | the routes above | `core/ApiClient.kt` |
| `GuardianWatch.events(in:)` | compares polls: each emergency is announced once when it opens, and "all clear" once when it closes (only if its opening was seen). Keep `announcedOpen` / `announcedClosed` across restarts | a data class with the same function; save it in SharedPreferences |
| `GuardianText` | every string: notification title and body, headline, detail, reading, model line, all-clear reason, regional emergency number | copy the strings exactly; `GuardianTests` shows the expected text |
| `KineonGuardian/GuardianStore.swift` | app state: server address, sign-in, link, poll every 5 s, answer, notifications | a ViewModel (`StateFlow`) |

Notification text, from the tests:

- Start: **"Tremor emergency: Aniket"**, "Tremor-like movement since 8:00 AM (4 tremor readings, peak 53 of 100, 5.0 Hz). Location: 12.97160, 77.59460 (within 15 m). Open Kineon Guardian and check on Aniket."
- Simulated: the title starts **"SIMULATED · "**.
- All clear: **"All clear: Aniket"**, "Aniket says it was a false alarm (brushing teeth)."

## Screens (`ios/KineonGuardian/`)

1. **Connect** (`ConnectView.swift`), one screen in three steps: server address and **Test connection**; sign in or create a guardian account; the patient's name and phone number (kept on the device, for the Call button) and the invite code.
2. **Three tabs** after connecting:
   - **Now** (`HomeView.swift`): a status card (green *All quiet*, orange *Watching*, red *Emergency*) with when the watch last sent a reading (`GuardianText.watchSeen`) and "Updated 3:07:35 PM" or "Server unreachable"; the newest reading with the model's line and a SIMULATED badge; a chart of the last hour's scored readings (refused ones are counted, never drawn as zero; emergencies shaded red); Call patient and Call 112.
   - **History** (`HistoryTab.swift`): today's tremor time, possible tremor (kept apart), watch worn, typical rhythm, worst hour and emergencies, with an hour-by-hour chart (`GET /daily`); 14 days of tremor minutes; past emergencies with how each ended (`GuardianText.outcome`).
   - **Info** (`InfoTab.swift`): the patient's name, phone and ID; what each colour means; what to do in an emergency; whether notifications are on; what is shared; server and sign out.
3. **Emergency** (`EmergencyView.swift`), full screen, opens by itself for each new emergency: SIMULATED badge; since when and the measures; a map of the location with **Open in Maps**; **Call patient**, **Call emergency services** (112, 911, 999 or 000 by region); **I checked on them** → *It was tremor* or *It was a false alarm*. When the patient calls a false alarm it turns green, "All clear", with their reason.

## The patient's side (Kineon iPhone app)

- Account, Guardian alerts: **Share my location with my guardians in an emergency** (When In Use location; sent every 60 s, every 15 s during an emergency, while the app is open). `ios/TremorTrack/Patient/PatientEmergency.swift`.
- Summary: a red banner while an emergency is open, "Your guardian has been alerted", with **It's a false alarm** and a reason (brushing teeth, writing, exercising, cooking, shivering, testing the app). The patient also gets a notification once.

## Background and push

- **iPhone**: notifications arrive while Kineon Guardian is open or was used recently. iOS lets an app check in the background only when it chooses (`BGAppRefreshTask`, often 15 minutes or more). Instant alerts with the app closed need Apple push, which needs the paid developer program; the team decided not to set it up. For a demo, keep the app open.
- **Android** can do better without push: a foreground service with an ongoing "Watching Aniket" notification that polls `/live` every 15 s and posts the emergency as a high-priority notification even when the app is closed. Ask for `POST_NOTIFICATIONS` (Android 13+).

## Try it end to end

1. Start the backend on the Mac: `cd backend && KINEON_MODEL=data/models/<model>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`.
2. Patient iPhone, Kineon: Account → Scoring → **Score on this iPhone off**; server address set; Guardian alerts → sign in or create the patient account → turn on location sharing → **Create invite code**.
3. Guardian iPhone (or the same one), Kineon Guardian: server address → Test connection → create a guardian account → name, phone, invite code → Link patient.
4. Watch: Simulate → Simulate 30 s. Within about 20 s the guardian's phone shows a **SIMULATED** emergency with the location; the patient's Summary shows the banner.
5. Patient: **It's a false alarm** → Brushing teeth. The guardian's screen turns green, "All clear", with the reason.

Tests: `backend/tests/test_guardian_emergency.py`; `ios/TremorKit/Tests/TremorKitTests/GuardianTests.swift`; and against a running backend `TREMORKIT_LIVE_URL=http://localhost:8000 swift test --filter LiveGuardianTests`.
