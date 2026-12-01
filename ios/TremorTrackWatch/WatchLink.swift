// The watch queues windows and doses with WatchConnectivity. When the phone is reachable it also sends fresh
// windows immediately. The phone uses the same upload ID for both deliveries.
// The phone posts them to the backend and sends back the score, by message (fast) and application context (lasting).
import Foundation
import Observation
import TremorKit
import WatchConnectivity
import WatchKit

@MainActor @Observable
final class WatchLink: NSObject {
    private(set) var context = PhoneContext(patientId: nil)
    private(set) var phoneReachable = false
    /// Windows and doses handed to the system that the phone has not picked up yet.
    private(set) var waiting = 0
    private(set) var sentThisSession = 0
    /// Set when a fresh reading is clearly higher than the patient's usual. The live screen offers Calm Mode.
    var higherThanUsual = false
    private var lastAlert = Date.distantPast
    /// Diagnostics: when anything last arrived from the phone (context or message).
    private(set) var lastFromPhone: Date?
    /// The latest score for the "Simulated tremor" demo, and when it arrived. Kept apart from `context`.
    private(set) var simulatedScore: ScoreResult?
    private(set) var simulatedScoreAt: Date?
    /// Why the last simulated window did not reach the phone, if it didn't.
    private(set) var simulatedSendError: String?

    override init() {
        super.init()
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    var patientId: String? { context.patientId }

    func send(_ w: MotionWindow) {
        guard let data = WatchWire.encode(w) else { return }
        let session = WCSession.default
        let payload = [WatchWire.window: data]
        session.transferUserInfo(payload)
        if session.isReachable, Date().timeIntervalSince(w.startedAt) < 120 {
            session.sendMessage(payload, replyHandler: nil, errorHandler: nil)
        }
        sentThisSession += 1
        refreshWaiting()
    }

    /// Sends a simulated window: by message when the phone is reachable (fast), otherwise queued like a reading,
    /// and queued too if the message fails. It always carries the simulated patient ID, so the phone never files it
    /// as a reading, however late it arrives. Right after live tracking stops, the phone can read as unreachable for
    /// a moment, so this waits up to 5 s for it first.
    func sendSimulated(_ w: MotionWindow) async {
        guard let data = WatchWire.encode(w) else { return }
        let payload = [WatchWire.simulatedWindow: data]
        simulatedSendError = nil
        for _ in 0..<50 where !WCSession.default.isReachable {
            try? await Task.sleep(for: .milliseconds(100))
        }
        refreshWaiting()
        if WCSession.default.isReachable {
            log("sim window \(data.count) bytes: sent by message")
            WCSession.default.sendMessage(payload, replyHandler: nil) { [weak self] e in
                let text = e.localizedDescription
                Task { @MainActor in
                    self?.simulatedSendError = text
                    WCSession.default.transferUserInfo(payload)
                    self?.log("sim message failed (\(text)): queued instead")
                }
            }
        } else {
            WCSession.default.transferUserInfo(payload)
            log("sim window \(data.count) bytes: phone unreachable, queued")
        }
    }

    /// Diagnostics for the Simulate page, in Application Support/simulation-log.txt (last 200 lines). No patient data.
    func log(_ line: String) {
        let url = URL.applicationSupportDirectory.appending(path: "simulation-log.txt")
        try? FileManager.default.createDirectory(at: .applicationSupportDirectory, withIntermediateDirectories: true)
        var lines = ((try? String(contentsOf: url, encoding: .utf8)) ?? "").split(separator: "\n").map(String.init)
        lines.append("\(Date().ISO8601Format(.iso8601.time(includingFractionalSeconds: true))) \(line)")
        try? lines.suffix(200).joined(separator: "\n").write(to: url, atomically: true, encoding: .utf8)
    }

    func clearSimulatedScore() { simulatedScore = nil; simulatedScoreAt = nil; simulatedSendError = nil }

    fileprivate func applySimulated(_ r: ScoreResult) {
        log("sim score in: \(r.status.rawValue) \(r.reason ?? "-") \(r.tremorScore.map { String($0) } ?? "-")")
        simulatedScore = r
        simulatedScoreAt = .now
        lastFromPhone = .now
    }

    func logDose(_ d: DoseEvent) {
        guard let data = WatchWire.encode(d) else { return }
        WCSession.default.transferUserInfo([WatchWire.dose: data])
        refreshWaiting()
    }

    func refreshWaiting() {
        waiting = WCSession.default.outstandingUserInfoTransfers.count
        phoneReachable = WCSession.default.isReachable
    }

    fileprivate func apply(_ c: PhoneContext) {
        let isNew = c.latestAt != nil && c.latestAt != context.latestAt
        context = c
        lastFromPhone = .now
        refreshWaiting()
        // Buzz once for a fresh high reading, at most every 15 minutes.
        guard isNew, let at = c.latestAt, Date().timeIntervalSince(at) < 120,
              let score = c.latest?.tremorScore, c.latest?.status == .ok,
              UsualComparison(score: score, baseline: c.usual) == .higher,
              Date().timeIntervalSince(lastAlert) > 15 * 60 else { return }
        lastAlert = .now
        higherThanUsual = true
        WKInterfaceDevice.current().play(.notification)
    }
}

/// The dictionary's values are property-list types; decode before leaving the delegate queue.
private func snapshot(_ d: [String: Any]) -> PhoneContext { PhoneContext(d) }

extension WatchLink: WCSessionDelegate {
    nonisolated func session(_ s: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
        let c = snapshot(s.receivedApplicationContext)
        Task { @MainActor in apply(c) }
    }

    nonisolated func session(_ s: WCSession, didReceiveApplicationContext ctx: [String: Any]) {
        let c = snapshot(ctx)
        Task { @MainActor in apply(c) }
    }

    nonisolated func session(_ s: WCSession, didReceiveMessage message: [String: Any]) {
        // A simulated score is not a phone context: applying it as one would clear the patient ID.
        if message[WatchWire.simulatedScore] != nil {
            guard let r = WatchWire.decode(ScoreResult.self, from: message[WatchWire.simulatedScore]) else { return }
            Task { @MainActor in applySimulated(r) }
            return
        }
        let c = snapshot(message)
        Task { @MainActor in apply(c) }
    }

    /// A simulated score the phone had to queue because the watch was out of reach.
    nonisolated func session(_ s: WCSession, didReceiveUserInfo userInfo: [String: Any] = [:]) {
        guard let r = WatchWire.decode(ScoreResult.self, from: userInfo[WatchWire.simulatedScore]) else { return }
        Task { @MainActor in applySimulated(r) }
    }

    nonisolated func session(_ s: WCSession, didFinish transfer: WCSessionUserInfoTransfer, error: Error?) {
        Task { @MainActor in refreshWaiting() }
    }

    nonisolated func sessionReachabilityDidChange(_ s: WCSession) {
        Task { @MainActor in refreshWaiting() }
    }
}
