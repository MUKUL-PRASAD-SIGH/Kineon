import Foundation
import Testing
@testable import TremorKit

private let t0 = Date(timeIntervalSince1970: 1_800_000_000)
private let utc = TimeZone(identifier: "UTC")!

private func emergency(_ state: EmergencyState, id: String = "e1", simulated: Bool = false, by: String? = nil,
                       reason: String? = nil, location: PatientLocation? = nil) -> Emergency {
    Emergency(id: id, patientId: "p1", simulated: simulated, startedAt: t0, lastSeenAt: t0.addingTimeInterval(40),
              tremorWindows: 4, peakScore: 52.6, dominantHz: 5.04, state: state, location: location, resolvedBy: by,
              reason: reason)
}

private func live(_ e: Emergency?, state: GuardianState = .emergency) -> GuardianLive {
    GuardianLive(patientId: "p1", state: e?.state == .open ? .emergency : state, emergency: e)
}

@Test func eachEmergencyIsAnnouncedOnceThenAllClearOnce() {
    var watch = GuardianWatch()
    #expect(watch.events(in: live(emergency(.open))) == [.emergencyStarted(emergency(.open))])
    #expect(watch.events(in: live(emergency(.open))).isEmpty)  // the next poll: already told
    let closed = emergency(.falseAlarm, by: "patient", reason: "brushing teeth")
    #expect(watch.events(in: live(closed, state: .quiet)) == [.allClear(closed)])
    #expect(watch.events(in: live(closed, state: .quiet)).isEmpty)
}

@Test func anEmergencyThatClosedUnseenIsNotAnnounced() {
    var watch = GuardianWatch()
    #expect(watch.events(in: live(emergency(.ended, by: "timeout"), state: .quiet)).isEmpty)
    #expect(watch.events(in: live(nil, state: .quiet)).isEmpty)
}

@Test func theWatchSurvivesARestart() throws {
    var watch = GuardianWatch()
    _ = watch.events(in: live(emergency(.open)))
    var restored = try JSONDecoder().decode(GuardianWatch.self, from: JSONEncoder().encode(watch))
    #expect(restored.events(in: live(emergency(.open))).isEmpty)
}

@Test func theNotificationHasTheFullDetailsAndSaysSimulated() {
    let loc = PatientLocation(latitude: 12.97160, longitude: 77.59460, accuracyM: 15, at: t0)
    let (title, body) = GuardianText.notification(.emergencyStarted(emergency(.open, location: loc)), patientName: "Aniket", tz: utc)
    #expect(title == "Tremor emergency: Aniket")
    #expect(body == "Tremor-like movement since 8:00 AM (4 tremor readings, peak 53 of 100, 5.0 Hz). "
            + "Location: 12.97160, 77.59460 (within 15 m). Open Kineon Guardian and check on Aniket.")
    let (simTitle, simBody) = GuardianText.notification(.emergencyStarted(emergency(.open, simulated: true)), patientName: "Aniket", tz: utc)
    #expect(simTitle == "SIMULATED · Tremor emergency: Aniket")
    #expect(simBody.contains("Location not shared."))
}

@Test func allClearSaysWhy() {
    let (title, body) = GuardianText.notification(.allClear(emergency(.falseAlarm, by: "patient", reason: "brushing teeth")),
                                                  patientName: "Aniket")
    #expect(title == "All clear: Aniket")
    #expect(body == "Aniket says it was a false alarm (brushing teeth).")
    #expect(GuardianText.allClearLine(emergency(.ended, by: "timeout"), patientName: "A") == "No tremor-like movement for 10 minutes.")
}

@Test func aRefusedReadingIsNeverAZero() {
    let refused = TimelinePoint(at: t0, result: ScoreResult(status: .insufficientData, reason: "voluntary_movement"))
    #expect(GuardianText.reading(refused).hasPrefix("Not counted: "))
    #expect(!GuardianText.reading(refused).contains("0"))
    let scored = TimelinePoint(at: t0, result: ScoreResult(status: .ok, tremorScore: 52.6, dominantHz: 5.04))
    #expect(GuardianText.reading(scored) == "Tremor score 53 of 100 · 5.0 Hz")
}

@Test func simulatedPatientIdsCarryTheirPatient() {
    #expect(WatchWire.simulatedPatientId(for: "aniket") == "simulated-aniket")
    #expect(WatchWire.simulatedPatientId(for: nil) == "simulated-tremor")
    #expect(WatchWire.isSimulated("simulated-aniket") && !WatchWire.isSimulated("aniket"))
    #expect(GuardianText.emergencyNumber(region: "IN") == "112" && GuardianText.emergencyNumber(region: "us") == "911")
}


@Test func historyLinesSayHowItEndedAndWhenTheWatchWasLastSeen() {
    #expect(GuardianText.outcome(emergency(.falseAlarm, by: "patient", reason: "brushing teeth"), patientName: "Aniket")
            == "False alarm, said Aniket: brushing teeth")
    #expect(GuardianText.outcome(emergency(.ended, by: "timeout"), patientName: "A") == "Ended by itself")
    #expect(GuardianText.watchSeen(nil) == "No watch readings yet")
    #expect(GuardianText.watchSeen(t0, now: t0.addingTimeInterval(20)) == "Watch reading just now")
    #expect(GuardianText.watchSeen(t0, now: t0.addingTimeInterval(5 * 60)) == "Last watch reading 5 min ago")
    #expect(GuardianText.watchSeen(t0, now: t0.addingTimeInterval(40 * 60)).hasPrefix("No watch reading for 40 min"))
    #expect(GuardianText.duration(minutes: 85) == "1 h 25 min" && GuardianText.duration(minutes: 0.3) == "under 1 min")
}
