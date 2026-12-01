// The main watch screen: the latest score (or why there isn't one), Start/Stop, all-day recording,
// and whether readings reach the phone. Liquid Glass controls over a soft teal background.
import SwiftUI
import TremorKit

struct LiveView: View {
    @Binding var page: TremorTrackWatchApp.Page
    @Environment(WatchLink.self) private var link
    @Environment(WatchTracker.self) private var tracker
    /// Ticks every 5 s so a simulated result leaves the ring on time.
    @State private var now = Date()

    var body: some View {
        Group {
            if link.patientId == nil {
                SetupNeeded()
            } else {
                ScrollView {
                    VStack(spacing: 10) {
                        if link.higherThanUsual { higherBanner }
                        ScoreRing(display: display, progress: tracker.isTracking ? tracker.progress : nil, rulesScore: rulesScore)
                            .frame(width: 116, height: 116)
                            .padding(.top, 4)
                        caption
                        trackButton
                        allDayToggle
                        sessionToggle
                        footer
                    }
                }
            }
        }
        .navigationTitle("Kineon")
        .containerBackground(LinearGradient(colors: [.teal.opacity(0.55), .black], startPoint: .top, endPoint: .bottom),
                             for: .tabView)
        .onAppear { link.refreshWaiting() }
        .task {
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(5))
                now = .now
            }
        }
    }

    /// A Simulate-page result shows here, marked "Simulated", for up to 2 minutes, until a newer live reading arrives.
    /// It is never a reading: the phone does not save it.
    private var simulated: ScoreResult? {
        guard let r = link.simulatedScore, let at = link.simulatedScoreAt, now.timeIntervalSince(at) < 120,
              at > link.context.latestAt ?? .distantPast else { return nil }
        return r
    }

    /// The rules' score for a reading the model did not count, from the phone's model decision; shown grey in the ring.
    private var rulesScore: Double? {
        guard simulated == nil, let d = link.context.decision, let at = link.context.latestAt,
              abs(d.startedAt.timeIntervalSince(at)) < 1, d.rulesStatus == .ok else { return nil }
        return d.rulesScore
    }

    private var display: ScoreDisplay? { (simulated ?? link.context.latest).map { ScoreDisplay($0, source: .watch) } }

    private var higherBanner: some View {
        Button {
            link.higherThanUsual = false
            page = .calm
        } label: {
            VStack(alignment: .leading, spacing: 2) {
                Label("Higher than usual", systemImage: "waveform.path.ecg").font(.footnote.bold())
                Text("Rest your arm. Try Calm?").font(.caption2)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .buttonStyle(.glassProminent)
        .tint(.orange)
    }

    @ViewBuilder private var caption: some View {
        if let sim = simulated {
            VStack(spacing: 1) {
                Label("Simulated signal", systemImage: "waveform.badge.exclamationmark")
                    .font(.footnote.bold()).foregroundStyle(.orange)
                if sim.status == .ok, let hz = sim.dominantHz {
                    Text("Detected as tremor · \(hz, specifier: "%.1f") Hz").font(.footnote)
                } else if case let .notEnoughData(reason)? = display {
                    Text(reason).font(.caption2).foregroundStyle(.secondary).multilineTextAlignment(.center)
                }
                Text("Not a real reading, not saved").font(.system(size: 10)).foregroundStyle(.tertiary)
            }
        } else {
            realCaption
        }
    }

    /// The tremor model's answer for this reading, sent by the phone: changes with every window.
    @ViewBuilder private var modelLine: some View {
        if let d = link.context.decision, let at = link.context.latestAt, abs(d.startedAt.timeIntervalSince(at)) < 1 {
            let name = switch d.decision {
            case "tremor": "Tremor"
            case "not_tremor": "Not tremor"
            case "not_sure": "Not sure"
            case "quality": "Bad signal"
            default: "Rules only"
            }
            let pct = d.probability.map { " · \(Int(($0 * 100).rounded()))%" } ?? ""
            let rules = d.rulesStatus == .ok ? " · rules \(Int((d.rulesScore ?? 0).rounded()))" : ""
            Text("Model: \(name)\(pct)\(rules)").font(.caption2.bold())
                .foregroundStyle(d.decision == "tremor" ? .red : d.decision == "not_tremor" ? .green : .orange)
        }
    }

    @ViewBuilder private var realCaption: some View {
        switch (display, tracker.state) {
        case let (.notEnoughData(reason)?, _):
            VStack(spacing: 1) {
                Text(reason).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                modelLine
                if let at = link.context.latestAt {
                    Text("Reading \(at.formatted(date: .omitted, time: .standard))").font(.caption2).foregroundStyle(.secondary)
                }
            }
        case let (.score(v, low?, high?)?, _):
            VStack(spacing: 1) {
                if let cmp = UsualComparison(score: v, baseline: link.context.usual) {
                    Text(cmp.text).font(.footnote.bold()).foregroundStyle(cmp == .higher ? .orange : .primary)
                }
                Text("Likely \(Int(low.rounded()))–\(Int(high.rounded()))").font(.caption2).foregroundStyle(.secondary)
                modelLine
                if let at = link.context.latestAt {
                    Text("Reading \(at.formatted(date: .omitted, time: .standard))").font(.caption2).foregroundStyle(.secondary)
                }
                Text(link.lastFromPhone.map { "From iPhone \($0.formatted(date: .omitted, time: .standard))" } ?? "Nothing from iPhone yet")
                    .font(.system(size: 10)).foregroundStyle(.tertiary)
            }
        case let (_, .stopped(why)):
            Text(why).font(.footnote).foregroundStyle(.orange).multilineTextAlignment(.center)
        case (_, .tracking):
            Text("First reading in about 10 seconds. Keep your arm resting.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
        default:
            Text("Start a live session, or turn on all-day recording.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
    }

    private var trackButton: some View {
        Button {
            if tracker.isTracking { tracker.stop() } else { Task { await tracker.start() } }
        } label: {
            Label(tracker.isTracking ? "Stop live" : "Start live",
                  systemImage: tracker.isTracking ? "stop.fill" : "play.fill")
                .font(.headline)
                .frame(maxWidth: .infinity)
        }
        .buttonStyle(.glassProminent)
        .tint(tracker.isTracking ? .red : .teal)
        .disabled(tracker.state == .starting)
    }

    @ViewBuilder private var allDayToggle: some View {
        if AllDayRecorder.isAvailable || tracker.simulated {
            Toggle(isOn: Binding(get: { tracker.allDayOn }, set: { tracker.setAllDay($0) })) {
                VStack(alignment: .leading, spacing: 0) {
                    Text("All day").font(.footnote.bold())
                    Text(allDayStatus).font(.caption2).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 12).padding(.vertical, 6)
            .glassEffect(.regular, in: .rect(cornerRadius: 18))
            .disabled(!AllDayRecorder.isAvailable)
        }
    }

    /// For recording training data with the labeller: no time limit on live tracking, all-day recording off.
    private var sessionToggle: some View {
        Toggle(isOn: Binding(get: { tracker.recordingSession }, set: { tracker.setRecordingSession($0) })) {
            VStack(alignment: .leading, spacing: 0) {
                Text("Recording session").font(.footnote.bold())
                Text(tracker.recordingSession ? "No time limit · All day off" : "For labelled recording")
                    .font(.caption2).foregroundStyle(.secondary)
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 6)
        .glassEffect(.regular, in: .rect(cornerRadius: 18))
    }

    private var allDayStatus: String {
        if tracker.collecting { return "Collecting…" }
        guard tracker.allDayOn else { return "1 reading a minute, low battery use" }
        guard let last = tracker.allDay.lastCollected else { return "Recording" }
        return "Recording · up to \(last.formatted(date: .omitted, time: .shortened))"
    }

    private var footer: some View {
        VStack(spacing: 2) {
            if tracker.simulated {
                Label("Simulated signal", systemImage: "waveform.badge.exclamationmark")
                    .font(.caption2.bold()).foregroundStyle(.orange)
            }
            HStack(spacing: 4) {
                Circle().fill(link.phoneReachable ? .green : .secondary).frame(width: 6, height: 6)
                Text(link.phoneReachable ? "iPhone connected" : "iPhone away, readings saved")
            }
            .font(.caption2).foregroundStyle(.secondary)
            if link.waiting > 0 {
                Text("\(link.waiting) waiting to send").font(.caption2).foregroundStyle(.secondary)
            }
            if let bpm = tracker.heartRate {
                Label("\(Int(bpm)) bpm", systemImage: "heart.fill").font(.caption2).foregroundStyle(.pink)
            }
            if tracker.sessionKind == .foreground {
                Text("Keep the app open: background tracking isn't available.")
                    .font(.caption2).foregroundStyle(.orange).multilineTextAlignment(.center)
            }
        }
    }
}

/// Score 0–100 as an arc with its likely range behind it, on a glass disc. While measuring, a thin outer ring
/// fills over 10 seconds.
struct ScoreRing: View {
    let display: ScoreDisplay?
    let progress: Double?
    /// Shown grey, labelled "rules", when the reading was not counted as tremor but the rules scored it.
    var rulesScore: Double? = nil

    var body: some View {
        ZStack {
            Circle().fill(.clear).glassEffect(.regular, in: .circle)
            Circle().inset(by: 9).stroke(.white.opacity(0.12), lineWidth: 9)
            if case let .score(v, low, high) = display {
                if let low, let high {
                    Circle().inset(by: 9).trim(from: low / 100, to: high / 100)
                        .stroke(.teal.opacity(0.4), style: StrokeStyle(lineWidth: 9, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }
                Circle().inset(by: 9).trim(from: 0, to: max(0.01, v / 100))
                    .stroke(AngularGradient(colors: [.mint, .teal, .cyan], center: .center),
                            style: StrokeStyle(lineWidth: 9, lineCap: .round))
                    .rotationEffect(.degrees(-90))
            }
            if case .notEnoughData? = display, let r = rulesScore {
                Circle().inset(by: 9).trim(from: 0, to: max(0.01, r / 100))
                    .stroke(.gray, style: StrokeStyle(lineWidth: 9, lineCap: .round))
                    .rotationEffect(.degrees(-90))
            }
            if let progress {
                Circle().inset(by: 2).trim(from: 0, to: progress)
                    .stroke(.white.opacity(0.7), style: StrokeStyle(lineWidth: 2, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .animation(.linear(duration: 0.5), value: progress)
            }
            VStack(spacing: 0) {
                switch display {
                case let .score(v, _, _)?:
                    Text("\(Int(v.rounded()))").font(.system(size: 40, weight: .bold, design: .rounded)).monospacedDigit()
                        .contentTransition(.numericText())
                    Text("tremor").font(.caption2).foregroundStyle(.secondary)
                case .notEnoughData? where rulesScore != nil:
                    Text("\(Int((rulesScore ?? 0).rounded()))").font(.system(size: 40, weight: .bold, design: .rounded))
                        .monospacedDigit().foregroundStyle(.secondary).contentTransition(.numericText())
                    Text("rules").font(.caption2).foregroundStyle(.secondary)
                case .notEnoughData?:
                    Image(systemName: "exclamationmark.circle").font(.title2).foregroundStyle(.orange)
                    Text("Not enough\ndata").font(.caption2).multilineTextAlignment(.center)
                case nil:
                    Image(systemName: "waveform.path").font(.title2).foregroundStyle(.teal)
                    Text("No reading").font(.caption2).foregroundStyle(.secondary)
                }
            }
        }
        .animation(.smooth, value: display)
    }
}

private struct SetupNeeded: View {
    var body: some View {
        ScrollView {
            VStack(spacing: 8) {
                Image(systemName: "iphone.and.arrow.forward").font(.title2).foregroundStyle(.teal)
                    .frame(width: 48, height: 48).glassEffect(.regular, in: .circle)
                Text("Finish setup on your iPhone").font(.headline).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Text("Open Kineon on your iPhone and sign in. This watch picks it up automatically.")
                    .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 4)
        }
    }
}
