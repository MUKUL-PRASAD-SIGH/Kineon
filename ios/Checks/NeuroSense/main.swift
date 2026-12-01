// Checks the iPhone NeuroSense wrapper (TremorTrack/NeuroSense.swift) against the Python backend reference windows in
// core/neurosense/tests/fixtures. Run: ios/check-neurosense.sh (builds the Rust scorer for this Mac, then runs this).
import Foundation
struct Fixture: Decodable { let name: String; let sample_rate_hz: Double; let accel_micro_g: [[Int]]; let expected: Expected
    struct Expected: Decodable { let status: String; let reason: String?; let tremor_score: Double?; let dominant_hz: Double? } }
var fails = 0, n = 0
let lines = try! String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8).split(separator: "\n")
for l in lines {
    let f = try! JSONDecoder().decode(Fixture.self, from: Data(l.utf8))
    let w = MotionWindow(patientId: "t", startedAt: Date(), sampleRateHz: f.sample_rate_hz,
                         accel: f.accel_micro_g.map { Vec3(Double($0[0]) / 1e6, Double($0[1]) / 1e6, Double($0[2]) / 1e6) })
    let sem = DispatchSemaphore(value: 0); nonisolated(unsafe) var r: ScoreResult?
    Task { r = try? await NeuroSense.score(w); sem.signal() }; sem.wait()
    n += 1
    guard let r else { print("FAIL \(f.name): no result"); fails += 1; continue }
    let ok = r.status.rawValue == f.expected.status && r.reason == f.expected.reason
        && abs((r.tremorScore ?? -1) - (f.expected.tremor_score ?? -1)) <= 0.15
        && abs((r.dominantHz ?? -1) - (f.expected.dominant_hz ?? -1)) <= 0.15
    print(ok ? "ok  " : "FAIL", f.name, r.status.rawValue, r.reason ?? "-", r.tremorScore.map { String($0) } ?? "-", "| expected", f.expected.status, f.expected.reason ?? "-", f.expected.tremor_score.map { String($0) } ?? "-")
    if !ok { fails += 1 }
}
print("\(n - fails) of \(n) match the Python backend"); exit(fails == 0 ? 0 : 1)
