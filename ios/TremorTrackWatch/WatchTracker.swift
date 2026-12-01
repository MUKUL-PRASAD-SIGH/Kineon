// Start/stop tracking on the watch: the session that keeps it running, the motion capture, and the relay to the phone.
import Foundation
import Observation
import TremorKit
import WatchKit

@MainActor @Observable
final class WatchTracker {
    enum State: Equatable { case idle, starting, tracking, stopped(String) }

    private(set) var state: State = .idle
    private(set) var sessionKind: TrackingSession.Kind?
    /// 0...1 through the current 10-second window.
    private(set) var progress = 0.0
    private(set) var heartRate: Double?
    let simulated = !MotionCapture.hasSensor

    let link: WatchLink
    let allDay = AllDayRecorder()
    private(set) var allDayOn: Bool
    private(set) var collecting = false
    private var liveSince: Date?
    private var autoStop: Task<Void, Never>?
    /// Live tracking runs a workout session, which costs as much battery as an indoor workout.
    /// shortcut: 30 minutes chosen to cover a symptom episode; all-day recording covers the rest.
    static let liveLimit: TimeInterval = 30 * 60

    /// Recording session for collecting training data (docs/laptop-a-data-and-backend.md): no 30-minute limit,
    /// and all-day recording off, because its late-arriving windows would mix with the labeller's labels.
    private(set) var recordingSession = UserDefaults.standard.bool(forKey: "recordingSession")
    private let capture = MotionCapture()
    private let session = TrackingSession()

    init(link: WatchLink) {
        self.link = link
        allDayOn = allDay.enabled
        session.onHeartRate = { [weak self] bpm in
            self?.heartRate = bpm
            self?.capture.setHeartRate(bpm)
        }
        session.onEnded = { [weak self] why in self?.finish(why) }
    }

    var isTracking: Bool { state == .tracking || state == .starting }

    func start() async {
        guard !isTracking, let patientId = link.patientId else { return }
        state = .starting
        sessionKind = await session.start()
        guard state == .starting else { return }  // stopped while starting
        capture.start(
            patientId: patientId,
            onWindow: { [weak self] w in Task { @MainActor in self?.link.send(w) } },
            onProgress: { [weak self] p in Task { @MainActor in self?.progress = p } }
        )
        state = .tracking
        liveSince = .now
        WKInterfaceDevice.current().play(.start)
        scheduleAutoStop()
    }

    func setRecordingSession(_ on: Bool) {
        recordingSession = on
        UserDefaults.standard.set(on, forKey: "recordingSession")
        if on {
            if allDayOn { setAllDay(false) }
            autoStop?.cancel()
            autoStop = nil
        } else if state == .tracking {
            scheduleAutoStop()
        }
    }

    private func scheduleAutoStop() {
        autoStop?.cancel()
        guard !recordingSession else { autoStop = nil; return }
        autoStop = Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.liveLimit))
            guard !Task.isCancelled, let self, self.state == .tracking else { return }
            self.finish(self.allDayOn ? "Stopped after 30 minutes to save battery. All-day recording carries on."
                                      : "Stopped after 30 minutes to save battery.", alert: false)
            WKInterfaceDevice.current().play(.stop)
        }
    }

    func stop() {
        guard isTracking else { return }
        finish(nil)
        WKInterfaceDevice.current().play(.stop)
    }

    // MARK: All-day recording

    func setAllDay(_ on: Bool) {
        if on, recordingSession { setRecordingSession(false) }
        allDay.enabled = on
        allDayOn = on
        if on { allDay.arm(); AllDayRecorder.scheduleRefresh() }
    }

    /// Collects recorded data and sends it to the phone. Foreground calls catch up further than background ones.
    func collectAllDay(background: Bool) async {
        guard allDay.enabled, !collecting, !isTracking, let patientId = link.patientId else { return }
        collecting = true
        defer { collecting = false }
        allDay.arm()
        // Background refreshes get a few seconds of CPU, so they take a short slice; opening the app catches up.
        let windows = await allDay.collect(patientId: patientId, maxSpan: background ? 20 * 60 : 4 * 3600)
        windows.forEach(link.send)
        AllDayRecorder.scheduleRefresh()
    }

    private func finish(_ why: String?, alert: Bool = true) {
        autoStop?.cancel()
        autoStop = nil
        if let liveSince { allDay.noteLive(from: liveSince, to: .now) }
        liveSince = nil
        capture.stop()
        session.stop()
        progress = 0
        heartRate = nil
        sessionKind = nil
        state = why.map(State.stopped) ?? .idle
        if why != nil, alert { WKInterfaceDevice.current().play(.failure) }
    }
}
