// The Rust NeuroSense scorer (core/neurosense), on the phone: quality checks and the rule-based score, no server.
// Linked only into the TremorTrackPatientDemo target (ON_DEVICE_DEMO), from build/NeuroSense.xcframework made by
// build-neurosense.sh. Other targets get a stub that reports the scorer as unavailable. Twin of android NeuroSense.kt.
import Foundation
#if canImport(TremorKit)
import TremorKit
#endif
#if ON_DEVICE_DEMO
import NeuroSenseFFI
#endif

enum NeuroSense {
    enum Failure: LocalizedError {
        case unavailable, unreadable
        var errorDescription: String? {
            switch self {
            case .unavailable: "The on-device scorer is not in this build."
            case .unreadable: "The on-device scorer could not read this window."
            }
        }
    }

    #if ON_DEVICE_DEMO
    static let isAvailable = true
    #else
    static let isAvailable = false
    #endif

    /// The scorer's input: rate and acceleration in g, as in core/neurosense MotionWindow.
    private struct NativeWindow: Encodable {
        let sampleRateHz: Double
        let accel: [[Double]]
        enum CodingKeys: String, CodingKey { case sampleRateHz = "sample_rate_hz", accel }
    }

    /// Scores one window on the phone, off the main thread. Throws only when the scorer can't run or read it;
    /// an unusable window comes back as a normal "insufficient_data" result.
    static func score(_ w: MotionWindow) async throws -> ScoreResult {
        let input = try JSONEncoder().encode(NativeWindow(sampleRateHz: w.sampleRateHz, accel: w.accel.map { [$0.x, $0.y, $0.z] }))
        return try await Task.detached(priority: .userInitiated) { try scoreJSON(input) }.value
    }

    static func scoreJSON(_ input: Data) throws -> ScoreResult {
        #if ON_DEVICE_DEMO
        guard let json = String(data: input, encoding: .utf8) else { throw Failure.unreadable }
        guard let out = json.withCString({ neurosense_score_json_v1($0) }) else { throw Failure.unreadable }
        defer { neurosense_free_json_v1(out) }
        return try JSONDecoder().decode(ScoreResult.self, from: Data(String(cString: out).utf8))
        #else
        throw Failure.unavailable
        #endif
    }
}
