// "Simulated tremor": lets someone without a tremor feel a rest-tremor rhythm on the wrist and watch Kineon detect it.
// The signal is computer-made (SyntheticSignal.parkinsonLike), never the watch's sensor, and every state of this
// screen says "Simulated signal". Windows go to the phone under WatchWire.simulatedPatientId by message only:
// the phone sends them to the same scorer and model as real readings, and nothing is saved anywhere.
import SwiftUI
import TremorKit
import WatchKit

struct SimulationView: View {
    /// Three 10-second windows: enough to show the detection settle.
    private static let windows = 3
    private static let hz = 5.0

    @Environment(WatchLink.self) private var link
    @Environment(WatchTracker.self) private var tracker
    @State private var running: Task<Void, Never>?
    @State private var feel = true
    @State private var progress = 0.0
    @State private var sent = 0
    @State private var detected = 0
    @State private var scored = 0
    @State private var pulse = false
    @State private var note: String?

    var body: some View {
        ScrollView {
            VStack(spacing: 8) {
                Label("Simulated signal", systemImage: "waveform.badge.exclamationmark")
                    .font(.caption.bold()).foregroundStyle(.orange)
                ScoreRing(display: display, progress: running == nil ? nil : progress)
                    .frame(width: 104, height: 104)
                    .scaleEffect(pulse ? 1.03 : 1)
                caption
                if running == nil {
                    Toggle("Feel the rhythm", isOn: $feel).font(.footnote)
                        .padding(.horizontal, 12).padding(.vertical, 4)
                        .glassEffect(.regular, in: .rect(cornerRadius: 18))
                    Button { start() } label: {
                        Label("Simulate 30 s", systemImage: "play.fill").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.glassProminent).tint(.orange)
                    if tracker.isTracking {
                        Text("Live tracking stops while simulating, so the two never mix.")
                            .font(.caption2).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    }
                } else {
                    Button("Stop", role: .cancel) { running?.cancel() }.buttonStyle(.glass)
                }
                Text("A computer-made Parkinson's-like rest tremor, about 5 per second. Not a recording, never saved.")
                    .font(.system(size: 10)).foregroundStyle(.tertiary).multilineTextAlignment(.center)
            }
            .padding(.horizontal)
        }
        .navigationTitle("Simulate")
        .containerBackground(LinearGradient(colors: [.orange.opacity(0.45), .black], startPoint: .top, endPoint: .bottom),
                             for: .tabView)
        .onDisappear { running?.cancel() }
        .onChange(of: link.simulatedScoreAt) {
            guard sent > scored, let r = link.simulatedScore else { return }
            scored += 1
            if r.status == .ok { detected += 1 }
        }
    }

    private var display: ScoreDisplay? {
        guard sent > 0, let r = link.simulatedScore else { return nil }
        return ScoreDisplay(r, source: .watch)
    }

    @ViewBuilder private var caption: some View {
        if let note {
            Text(note).font(.footnote).foregroundStyle(.orange).multilineTextAlignment(.center)
        } else if let e = link.simulatedSendError, sent > scored {
            Text("The iPhone did not get it: \(e)").font(.footnote).foregroundStyle(.orange).multilineTextAlignment(.center)
        } else if let r = link.simulatedScore, sent > 0 {
            VStack(spacing: 1) {
                if r.status == .ok, let hz = r.dominantHz {
                    Text("Detected as tremor · \(hz, specifier: "%.1f") Hz").font(.footnote.bold())
                } else if case let .notEnoughData(reason)? = display {
                    Text(reason).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                }
                Text("\(detected) of \(scored) simulated windows detected").font(.caption2).foregroundStyle(.secondary)
            }
        } else if running != nil {
            Text("First result in about 10 seconds.").font(.footnote).foregroundStyle(.secondary)
        } else {
            Text("Feel a rest-tremor rhythm and see Kineon score it, with the same scorer as real readings.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
    }

    private func start() {
        link.clearSimulatedScore()
        sent = 0; detected = 0; scored = 0; note = nil; progress = 0
        // The simulation's taps would shake the real sensor, so live tracking stops first.
        if tracker.isTracking { tracker.stop(); link.log("live tracking stopped for the simulation") }
        link.log("simulation started; phone reachable \(link.phoneReachable)")
        let feelIt = feel
        running = Task {
            let haptics = feelIt ? Task { await playRhythm() } : nil
            defer { haptics?.cancel(); pulse = false; running = nil }
            for i in 0..<Self.windows {
                let startedAt = Date()
                let ticks = 50
                for t in 1...ticks {  // 10 s, drawn in 0.2 s steps so the ring and pulse keep the tremor's beat
                    guard (try? await Task.sleep(for: .milliseconds(200))) != nil else { return }
                    progress = Double(t) / Double(ticks)
                    pulse.toggle()
                }
                let sim = SyntheticSignal.parkinsonLike(hz: Self.hz, seed: UInt64.random(in: 0...UInt64(1 << 32)))
                // Rounded to a millionth (of a g, of a rad/s), far below sensor noise, so the message stays well
                // under WatchConnectivity's 64 KB limit (full doubles made it about 63 KB, and big ones were dropped).
                let micro = { (v: Vec3) in Vec3((v.x * 1e6).rounded() / 1e6, (v.y * 1e6).rounded() / 1e6, (v.z * 1e6).rounded() / 1e6) }
                let w = MotionWindow(patientId: WatchWire.simulatedPatientId, startedAt: startedAt,
                                     sampleRateHz: SyntheticSignal.sampleRate, accel: sim.accel.map(micro),
                                     gyro: sim.gyro.map(micro))
                sent = i + 1
                await link.sendSimulated(w)
            }
            haptics?.cancel()
            // Give the phone up to 15 s to answer the last window (longer when it had to be queued).
            for _ in 0..<150 where scored < sent {
                guard (try? await Task.sleep(for: .milliseconds(100))) != nil else { return }
            }
            WKInterfaceDevice.current().play(.success)
        }
    }

    /// One light tap per beat of the simulated tremor. watchOS may drop taps played this close together, so the
    /// feel is an approximation of the rhythm; the scored signal does not depend on it.
    private func playRhythm() async {
        let device = WKInterfaceDevice.current()
        while !Task.isCancelled {
            device.play(.click)
            try? await Task.sleep(for: .milliseconds(Int(1000 / Self.hz)))
        }
    }
}
