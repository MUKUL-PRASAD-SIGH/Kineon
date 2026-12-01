// The iPhone end of WatchConnectivity. Receives windows and doses from the watch (transferUserInfo, guaranteed
// delivery) and keeps the watch up to date with the patient ID and the latest score.
import Foundation
import Observation
import TremorKit
import WatchConnectivity

@MainActor @Observable
final class PhoneWatchLink: NSObject {
    private(set) var supported = WCSession.isSupported()
    private(set) var activated = false
    private(set) var paired = false
    private(set) var watchAppInstalled = false
    private(set) var reachable = false
    /// Diagnostics shown in Account: when a score was last handed to the watch, and the last error iOS gave.
    private(set) var lastPushAt: Date?
    private(set) var lastPushError: String?

    @ObservationIgnored var onWindow: ((MotionWindow) -> Void)?
    @ObservationIgnored var onDose: ((DoseEvent) -> Void)?
    /// A window from the watch's "Simulated tremor" demo: scored, never saved or queued.
    @ObservationIgnored var onSimulatedWindow: ((MotionWindow) -> Void)?
    @ObservationIgnored var onActivated: (() -> Void)?

    override init() {
        super.init()
        guard supported else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    /// Sends the whole state. Application context survives until the watch next runs; the message is just faster.
    /// Sends the latest score and setup to the watch. Not gated on `watchAppInstalled`: iOS can report false for a
    /// watch app installed straight from Xcode, which silently stopped every update. Sending with no app is harmless.
    func push(_ c: PhoneContext) {
        guard activated else { lastPushError = "Watch connection not started yet"; return }
        guard paired else { lastPushError = "iOS reports no paired watch"; return }
        let d = c.dictionary
        do {
            try WCSession.default.updateApplicationContext(d)
            lastPushAt = .now
            lastPushError = nil
        } catch {
            lastPushError = error.localizedDescription
        }
        if reachable {
            WCSession.default.sendMessage(d, replyHandler: nil) { [weak self] e in
                let text = e.localizedDescription
                Task { @MainActor in self?.lastPushError = "Message: \(text)" }
            }
        }
    }

    /// The score for a simulated window. A message only: the demo screen is open, so the watch is reachable.
    /// By message when the watch is reachable, otherwise (or if the message fails) queued; the watch reads both.
    /// Returns how it was sent, for the simulation log.
    @discardableResult
    func sendSimulatedScore(_ r: ScoreResult) -> String {
        guard let data = WatchWire.encode(r) else { return "not encodable" }
        let payload = [WatchWire.simulatedScore: data]
        guard WCSession.default.isReachable else {
            WCSession.default.transferUserInfo(payload)
            return "queued (watch unreachable)"
        }
        WCSession.default.sendMessage(payload, replyHandler: nil) { _ in WCSession.default.transferUserInfo(payload) }
        return "by message"
    }

    private func apply(_ state: WatchState) {
        let firstActivation = !activated && state.activated
        activated = state.activated
        paired = state.paired
        watchAppInstalled = state.installed
        reachable = state.reachable
        if firstActivation || state.installed { onActivated?() }
    }

    private func receive(_ r: Received) {
        if let w = r.window { onWindow?(w) }
        if let d = r.dose { onDose?(d) }
        if let w = r.simulated { onSimulatedWindow?(w) }
    }
}

/// A Sendable snapshot, read on the delegate's queue so the WCSession itself never crosses to the main actor.
private struct WatchState: Sendable {
    let activated, paired, installed, reachable: Bool
    init(_ s: WCSession) {
        activated = s.activationState == .activated
        paired = s.isPaired; installed = s.isWatchAppInstalled; reachable = s.isReachable
    }
}

private struct Received: Sendable {
    let window: MotionWindow?
    let dose: DoseEvent?
    let simulated: MotionWindow?
    init(_ d: [String: Any]) {
        window = WatchWire.decode(MotionWindow.self, from: d[WatchWire.window])
        simulated = WatchWire.decode(MotionWindow.self, from: d[WatchWire.simulatedWindow])
        dose = WatchWire.decode(DoseEvent.self, from: d[WatchWire.dose])
    }
}

extension PhoneWatchLink: WCSessionDelegate {
    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
        let s = WatchState(session)
        Task { @MainActor in apply(s) }
    }

    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}

    nonisolated func sessionDidDeactivate(_ session: WCSession) {
        session.activate()  // the user switched watches
    }

    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        let s = WatchState(session)
        Task { @MainActor in apply(s) }
    }

    nonisolated func sessionReachabilityDidChange(_ session: WCSession) {
        let s = WatchState(session)
        Task { @MainActor in apply(s) }
    }

    nonisolated func session(_ session: WCSession, didReceiveUserInfo userInfo: [String: Any] = [:]) {
        let r = Received(userInfo)
        Task { @MainActor in receive(r) }
    }

    nonisolated func session(_ session: WCSession, didReceiveMessage message: [String: Any]) {
        let r = Received(message)
        Task { @MainActor in receive(r) }
    }
}
