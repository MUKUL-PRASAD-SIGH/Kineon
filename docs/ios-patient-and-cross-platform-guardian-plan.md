# iOS Patient parity and cross-platform Guardian sharing

Extend the existing SwiftUI Kineon app so an iPhone can act as the Patient or Guardian alongside the Android app. Use one FastAPI contract and one pairing flow for both directions. The first milestone is a two-phone demo over Wi-Fi using the current scored-window API. It includes real motion from test handsets, stored under synthetic test accounts. [FastAPI phone setup](fastapi-phone-setup.md)

| Direction | Patient sends | Guardian verifies |
| --- | --- | --- |
| iPhone Patient → Android Guardian | Start a live phone recording and upload motion windows for FastAPI scoring. | The Android app displays the score, timestamp, reading details, and updated trends. |
| Android Patient → iPhone Guardian | Start a live recording in the networked Android app and upload the same window shape. | The iPhone shows the same reading and trends for the linked Patient. |

Both directions use the Patient's eight-character server invite. Pairing does not depend on the phone brands or a USB connection. For the current one-pair demo configuration, run the two directions independently with distinct test accounts and Patient IDs.

## Existing code and gaps

| Area | What exists | Work for parity |
| --- | --- | --- |
| iPhone Patient capture | Core Motion, a 30-second phone test, roughly 10-second live windows, an offline upload queue, cached history, and a device-key header on API requests. | Verify the iPhone upload on hardware against an Android Guardian. Add the same four-week and four-month trend view and concise reading details where needed. |
| iPhone onboarding and pairing | Patient and Guardian role screens, server registration, server invites, and the Guardian alert card. | Put the server URL and connection check where both roles can reach them. Verify that the Patient ID entered in setup matches the server account before sharing. |
| iPhone Guardian | Server pairing and watch-alert polling. | Add Swift models and API calls for latest phone readings and trends. Add the live reading card and charts. |
| FastAPI | One configured Patient ID, Guardian account, and recording-device fingerprint for live phone sharing. Legacy phone uploads include a device key. | Use the existing setup for the first device demo. Before wider use, replace the process-wide mapping with authenticated device enrollment and durable per-pair sharing permissions. |

Start with [iOS project targets](../ios/project.yml), [iPhone capture](../ios/TremorTrack/LiveTremor.swift), [iPhone app model](../ios/TremorTrack/AppModel.swift), [Swift HTTP client](../ios/TremorKit/Sources/TremorKit/APIClient.swift), and [iOS pairing and alert views](../ios/TremorTrack/ServerViews.swift). The working Android reference is [ServerCards](../android/app/src/main/kotlin/com/kineon/tremortrack/ui/ServerCards.kt) and [PhoneTrends](../android/app/src/main/kotlin/com/kineon/tremortrack/ui/PhoneTrends.kt).

## Milestone 1 Prove iPhone Patient to Android Guardian

1. On a Mac with Xcode and a Swift 6.4-compatible toolchain, run `swift test` in `ios/TremorKit`. Copy `ios/Config/Local.xcconfig.example` to the ignored `Local.xcconfig` and choose the development team locally. Run `xcodegen` from `ios/` when changing `project.yml`. Install the **TremorTrackPhoneOnly** scheme on a physical iPhone. The current deployment target is iOS 26.0. [Swift package](../ios/TremorKit/Package.swift) · [XcodeGen configuration](../ios/project.yml)
2. Connect the iPhone and Android Guardian to the same Wi-Fi as FastAPI, then use separate synthetic server accounts and an eight-character invite. Run one iPhone live recording to confirm that the server associates the phone window with the iPhone's device fingerprint. Configure the existing demo pair as described in the setup guide. Use the whole flow on physical devices to exercise local-network access and accelerometer delivery. [Apple local-network privacy guidance](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)
3. Record several iPhone windows. Check that `POST /v1/windows` succeeds and the Android Guardian shows matching results and increasing timestamps. A 30-second test uses `POST /v1/phone-test` and appears in Patient history. Keep this distinction visible in the app.

**Gate**

The Android Guardian renders two successive iPhone uploads over Wi-Fi. Confirm the display matches the corresponding stored result, including **Not enough data** for a refused window.

## Milestone 2 Add the iPhone Guardian live view and Patient charts

1. In **TremorKit**, mirror `LivePhoneReading` and `LivePhoneDay` from OpenAPI. Add typed calls for `GET /v2/patients/{pid}/live-phone-reading` and `GET /v2/patients/{pid}/live-phone-trends?months=true`. Decode a successful JSON `null` as no reading. Keep capture time as UTC on the wire, and treat the trend dates as calendar day values using the same UTC grouping as Android. Add decoding and transport tests for scores, refusals, empty history, and 401/403 responses. [OpenAPI contract](../contracts/openapi.json)
2. In **ServerSession**, keep live and trend state scoped to the current server, signed-in account, and selected Patient. Poll the latest reading every two seconds while Guardian home is visible and the app is active. Refresh trends when a new window arrives and periodically while idle. Cancel and clear state on sign-out, Patient or server change, and revoked access. Mark stale readings and distinguish a last-known value from a fresh one.
3. In **ServerViews**, show the score and estimated range, dominant frequency, sample count and rate, and window timestamp. Reuse the existing score display conventions and keep the separate sustained-alert flow. Add color-coded Weekly and Monthly series, gaps for missing dates, and a legend that identifies each line without relying on color alone. Any synthetic history in the configured demo gets one chart-level illustrative notice. Exclude it from real sensor-window totals and exports.
4. On the Patient side, reuse the iPhone's existing phone test, live recorder and upload queue. Match the Android Patient trend presentation using iPhone history and the same chart categories. Keep the networked build as the default for cross-platform sharing. If the offline Android Patient Demo also needs parity, add a separate iOS build configuration for the Rust NeuroSense scorer and validate its output against shared fixtures before enabling upload from that variant. [Android scoring variants](../README.md#android-on-device-patient-demo)

**Gate**

With the apps on Wi-Fi, the iPhone Guardian displays matching scores and trends from the Moto Patient. Both platforms can open their Patient charts and retain correct history after relaunch.

## Milestone 3 Replace manual pairing configuration for wider testing

1. Add authenticated Patient device enrollment and bind uploaded windows to the signed-in Patient and enrolled device on the server. Use a new authenticated upload path or a transition that keeps existing clients working during migration. Authorize each Guardian read against the active link and its sharing scope. Add revoke and device replacement flows. Test with two unrelated pairs to confirm isolation and account-role checks.
2. Keep server tokens and device credentials in protected platform storage. Move iOS session credentials from UserDefaults to Keychain, and migrate Android credentials to storage backed by Android Keystore. Use HTTPS with normal certificate validation for shared environments, and verify local-network permissions on physical iPhones. Check the iOS target's App Transport Security settings for the actual hostname or IP used in development. [Apple local-network privacy guidance](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) · [Apple App Transport Security local-network setting](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowslocalnetworking)
3. Give uploads a stable per-window identifier for retries. Preserve capture time separately from server receipt time, deduplicate retries, and keep delayed uploads from replacing newer displayed readings. Limit the Guardian response to processed results and aggregates. Set a retention policy for raw motion on shared deployments.

The private demo uses foreground polling. A later encrypted relay milestone would define endpoint identity and key rotation, acknowledged outbox delivery, reconnect and catch-up, revocation, and payload retention before opening the fixture-only control plane to clinical data. [Control-plane design and limits](control-plane.md)

## Release gates

| Check | Pass condition |
| --- | --- |
| Both directions on hardware | iPhone Patient → Android Guardian and Android Patient → iPhone Guardian pass with USB unplugged. Each direction shows matching score metadata and advances the chart as windows arrive. |
| Freshness | On the same Wi-Fi, measure from upload success to Guardian display. Target at least 19 of 20 visible windows within five seconds per direction. Report window acquisition time separately. |
| Offline and background | Interrupt Wi-Fi and resume it. Verify queued uploads use their original timestamps and that the Guardian shows a stale state until it reconnects. Verify polling resumes on foreground and stops on background. |
| Access control | Wrong roles, unlinked accounts, expired sessions, and revoked links cannot load another Patient's data. Retried windows are counted once. |
| Charts | Compare the iOS and Android daily aggregates with the API fixture across week, month, and UTC date boundaries. Verify color legends and missing-date gaps. |
| Contracts and builds | Regenerate OpenAPI and dashboard types after backend contract changes. Run backend tests, Android core tests and build, and TremorKit tests and the iOS device build on a Mac. |
