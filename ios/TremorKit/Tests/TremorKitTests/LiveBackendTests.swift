// End-to-end against a running backend. Skipped unless TREMORKIT_LIVE_URL is set, e.g.
//   (cd backend && KINEON_DB=/tmp/live.sqlite3 uv run uvicorn app.main:app --port 8000) &
//   TREMORKIT_LIVE_URL=http://localhost:8000 swift test
// Use a throwaway KINEON_DB: these tests write windows, doses and consents for a test patient.
import Foundation
import Testing
@testable import TremorKit

private let liveURL = ProcessInfo.processInfo.environment["TREMORKIT_LIVE_URL"].flatMap(URL.init(string:))

@Suite(.enabled(if: liveURL != nil, "set TREMORKIT_LIVE_URL to run against a backend"))
struct LiveBackendTests {
    let api = APIClient(baseURL: liveURL!)
    let pid = "tremorkit-test-\(UUID().uuidString.prefix(8))"

    @Test func tremorWindowIsScored() async throws {
        let r = try await api.postWindow(SyntheticSignal.window(patientId: pid, tremorHz: 6, tremorAmp: 0.1))
        #expect(r.status == .ok)
        #expect((r.dominantHz ?? 0) > 5 && (r.dominantHz ?? 0) < 7)
        let low = try #require(r.bandLow), high = try #require(r.bandHigh), s = try #require(r.tremorScore)
        #expect(low <= s && s <= high)
    }

    @Test func simulatedTremorIsScoredAndNotKept() async throws {
        let sim = SyntheticSignal.parkinsonLike(seed: 1)
        let w = MotionWindow(patientId: WatchWire.simulatedPatientId, startedAt: Date(), sampleRateHz: SyntheticSignal.sampleRate,
                             accel: sim.accel, gyro: sim.gyro)
        let r = try await api.postWindow(w)
        #expect(r.status == .ok && (4.5...5.5).contains(r.dominantHz ?? 0))
    }

    @Test func stillWindowIsRefusedNotZero() async throws {
        // Off the wrist: perfectly flat signal.
        let w = MotionWindow(patientId: pid, startedAt: Date(), sampleRateHz: 50,
                             accel: Array(repeating: Vec3(0, 0, 1), count: 500))
        let r = try await api.postWindow(w)
        #expect(r.status == .insufficientData && r.reason == "no_motion_signal" && r.tremorScore == nil)
    }

    @Test func walkingIsWithheld() async throws {
        let w = MotionWindow(patientId: pid, startedAt: Date(), sampleRateHz: SyntheticSignal.sampleRate,
                             accel: SyntheticSignal.walking(), source: .phone)
        let r = try await api.postPhoneTest(w)
        #expect(r.status == .insufficientData && r.reason == "voluntary_movement")
    }

    @Test func doseTimelineBaselineConsentRoundTrip() async throws {
        _ = try await api.postWindow(SyntheticSignal.window(patientId: pid, tremorHz: 6, tremorAmp: 0.1))
        try await api.postDose(patientId: pid, DoseEvent(takenAt: Date(), label: "Test dose", tags: [.caffeine]))
        let t = try await api.timeline(patientId: pid)
        #expect(t.points.count >= 1 && t.doses.first?.tags == [.caffeine] && !t.illustrative)
        _ = try await api.baseline(patientId: pid)
        let c = try await api.giveConsent(patientId: pid)
        try await api.withdrawConsent(patientId: pid, consentId: c.consentId)
        await #expect(throws: APIError.notFound) {
            try await api.withdrawConsent(patientId: pid, consentId: c.consentId)
        }
    }

    @Test func manualCalmGivesEpisodeAndAcceptsOutcome() async throws {
        _ = try await api.postWindow(SyntheticSignal.window(patientId: pid, tremorHz: 6, tremorAmp: 0.1))
        let d = try await api.evaluateCalm(patientId: pid, CalmEvaluateRequest(recentScore: 20, baselineScore: 20, manual: true))
        let id = try #require(d.episodeId)
        #expect(d.trigger && !d.tips.isEmpty)
        try await api.postCalmOutcome(patientId: pid, CalmOutcome(episodeId: id, tremorSettled: true))
    }

    @MainActor
    @Test func phoneTestScoresAndLandsOnTimeline() async throws {
        let api = api, pid = pid
        let test = PhoneTest(source: SyntheticMotionSource(pace: 0), score: { try await api.postPhoneTest($0) })
        await test.run(patientId: pid)
        guard case let .finished(.score(value, _, _)) = test.phase else {
            Issue.record("expected a score, got \(test.phase)"); return
        }
        #expect(value > 0)
        #expect(try await api.timeline(patientId: pid).points.count == 1)
    }

    @Test func unknownPatientIs404() async {
        await #expect(throws: APIError.notFound) { try await api.timeline(patientId: "nobody-\(UUID())") }
    }
}

// Guardian live phone readings against a running backend with one pairing enabled. Skipped unless these are set
// (the backend needs KINEON_LIVE_PHONE_PATIENT_ID / _GUARDIAN_ID / _DEVICE_HASH for the same pair and device key):
//   TREMORKIT_LIVE_URL, TREMORKIT_LIVE_PHONE_PID, TREMORKIT_LIVE_PHONE_DEVICE_KEY, TREMORKIT_LIVE_GUARDIAN_TOKEN
private let livePhone: (pid: String, key: String, token: String)? = {
    let e = ProcessInfo.processInfo.environment
    guard let p = e["TREMORKIT_LIVE_PHONE_PID"], let k = e["TREMORKIT_LIVE_PHONE_DEVICE_KEY"],
          let t = e["TREMORKIT_LIVE_GUARDIAN_TOKEN"] else { return nil }
    return (p, k, t)
}()

@Suite(.enabled(if: liveURL != nil && livePhone != nil, "set the TREMORKIT_LIVE_PHONE_* variables"), .serialized)
struct LivePhoneBackendTests {
    @Test func guardianSeesTheNewestPhoneWindowAndTrends() async throws {
        let lp = livePhone!
        let phone = APIClient(baseURL: liveURL!, patientDeviceKey: lp.key)
        var w = SyntheticSignal.window(patientId: lp.pid, tremorHz: 5, tremorAmp: 0.1)
        w.source = .phone
        w.startedAt = Date()
        let posted = try await phone.postWindow(w)
        let guardian = APIClient(baseURL: liveURL!)
        let r = try #require(try await guardian.latestLivePhoneReading(token: lp.token, patientId: lp.pid))
        #expect(abs(r.at.timeIntervalSince(w.startedAt)) < 0.01)
        #expect(r.result.status == posted.status && r.result.tremorScore == posted.tremorScore)
        #expect(r.sampleCount == w.accel.count && r.sampleRateHz == w.sampleRateHz)

        let days = try await guardian.livePhoneTrends(token: lp.token, patientId: lp.pid)
        let today = try #require(days.last)
        #expect(today.windows >= 1 && today.day == LivePhoneDay.summarize([TimelinePoint(at: w.startedAt, result: posted)])[0].day)
        let preview = try await guardian.livePhoneTrends(token: lp.token, patientId: lp.pid, illustrative: true)
        #expect(preview.count > 90)  // four calendar months of synthetic days
    }

    @Test func anotherPatientIsForbidden() async throws {
        let lp = livePhone!
        await #expect(throws: APIError.self) {
            try await APIClient(baseURL: liveURL!).latestLivePhoneReading(token: lp.token, patientId: lp.pid + "-other")
        }
    }
}

/// The guardian flow end to end, through the API client both apps use. Skipped unless TREMORKIT_LIVE_URL is set.
@Suite(.enabled(if: liveURL != nil, "set TREMORKIT_LIVE_URL to run against a backend"))
struct LiveGuardianTests {
    let api = APIClient(baseURL: liveURL!)

    private func pair() async throws -> (pid: String, patient: String, guardian: String) {
        let pid = "guardian-test-\(UUID().uuidString.prefix(8).lowercased())"
        let p = try await api.register(RegisterRequest(email: "\(pid)@example.invalid", password: "correct-horse",
                                                       role: .patient, patientId: pid))
        let g = try await api.register(RegisterRequest(email: "g-\(pid)@example.invalid", password: "correct-horse", role: .guardian))
        let code = try await api.inviteGuardian(token: p.token, patientId: pid).code
        _ = try await api.linkPatient(token: g.token, code: code)
        return (pid, p.token, g.token)
    }

    private func tremorMinute(as patientId: String) async throws {
        for i in 0..<4 {
            let sim = SyntheticSignal.parkinsonLike(seed: UInt64(i))
            _ = try await api.postWindow(MotionWindow(patientId: patientId, startedAt: Date().addingTimeInterval(Double(i * 10 - 40)),
                                                      sampleRateHz: SyntheticSignal.sampleRate, accel: sim.accel, gyro: sim.gyro))
        }
    }

    @Test func aMinuteOfTremorReachesTheGuardianAndTheFalseAlarmClearsIt() async throws {
        let (pid, patient, guardian) = try await pair()
        try await api.shareLocation(token: patient, patientId: pid,
                                    PatientLocation(latitude: 12.9716, longitude: 77.5946, accuracyM: 20, at: Date()))
        var watch = GuardianWatch()
        #expect(watch.events(in: try await api.guardianLive(token: guardian, patientId: pid)).isEmpty)

        try await tremorMinute(as: pid)
        let live = try await api.guardianLive(token: guardian, patientId: pid)
        let e = try #require(live.emergency)
        #expect(live.state == .emergency && e.state == .open && !e.simulated)
        #expect(e.location?.latitude == 12.9716)
        #expect(live.reading?.result.status == .ok)
        #expect(watch.events(in: live) == [.emergencyStarted(e)])

        _ = try await api.falseAlarm(token: patient, emergencyId: e.id, reason: "brushing teeth")
        let after = try await api.guardianLive(token: guardian, patientId: pid)
        #expect(after.state != .emergency && after.emergency?.state == .falseAlarm && after.emergency?.location == nil)
        let events = watch.events(in: after)
        #expect(events.count == 1)
        if case let .allClear(cleared)? = events.first {
            #expect(GuardianText.allClearLine(cleared, patientName: "Aniket") == "Aniket says it was a false alarm (brushing teeth).")
        }
    }

    @Test func aSimulationOpensASimulatedEmergency() async throws {
        let (pid, _, guardian) = try await pair()
        try await tremorMinute(as: WatchWire.simulatedPatientId(for: pid))
        let live = try await api.guardianLive(token: guardian, patientId: pid)
        #expect(live.state == .emergency && live.emergency?.simulated == true && live.readingSimulated)
        #expect(live.watchSeenAt == nil)  // nothing real was kept
        _ = try await api.answerEmergency(token: guardian, emergencyId: try #require(live.emergency).id,
                                          EmergencyAnswer(verdict: "false_alarm", note: "demo"))
        #expect(try await api.guardianLive(token: guardian, patientId: pid).emergency?.state == .falseAlarm)
    }
}
