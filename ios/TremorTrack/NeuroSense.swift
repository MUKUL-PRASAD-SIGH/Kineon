// The Rust NeuroSense scorer (core/neurosense), on the phone: quality checks, the rule-based score and, for watch
// windows, the embedded tremor model, the same decisions the backend's model gate makes. No server.
// Linked (NEUROSENSE) into TremorTrack and TremorTrackPatientDemo from build/NeuroSense.xcframework, made by
// build-neurosense.sh. The Patient Demo (ON_DEVICE_DEMO) always scores here; the main app does when the patient turns
// on "Score on this iPhone". TremorTrackPhoneOnly gets a stub. Twin of android NeuroSense.kt (rules only there).
import Foundation
#if canImport(TremorKit)
import TremorKit
#endif
#if NEUROSENSE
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

    #if NEUROSENSE
    static let isAvailable = true
    /// The embedded model's version, nil when the library has none (then the rules decide).
    static let modelVersion: String? = neurosense_model_version_v1().map { String(cString: $0) }
    #else
    static let isAvailable = false
    static let modelVersion: String? = nil
    #endif

    #if ON_DEVICE_DEMO
    static let isPatientDemoBuild = true
    #else
    static let isPatientDemoBuild = false
    #endif

    /// The scorer's input, as in core/neurosense MotionWindow. The model was trained on watch windows only, so like
    /// the backend it is asked for on watch windows and phone readings stay with the rules.
    private struct NativeWindow: Encodable {
        let sampleRateHz: Double
        let accel: [[Double]]
        let gyro: [[Double]]?
        let classifier: String
        enum CodingKeys: String, CodingKey { case sampleRateHz = "sample_rate_hz", accel, gyro, classifier }
    }

    /// What the Rust scorer adds to a ScoreResult: which way the model went, with what probability.
    private struct NativeVerdict: Decodable {
        let classifierStatus: String?
        let probability: Double?
        let modelVersion: String?
        enum CodingKeys: String, CodingKey {
            case classifierStatus = "classifier_status", probability, modelVersion = "model_version"
        }
    }

    /// Scores a window and says how, like the backend's GET /v2/model/recent rows: the model's answer next to the
    /// rules on their own (a second, rules-only pass, a few milliseconds). For the Summary's Model check card.
    static func decide(_ w: MotionWindow) async throws -> (ScoreResult, ModelDecision) {
        let gyro = w.gyro.flatMap { $0.count == w.accel.count ? $0.map { [$0.x, $0.y, $0.z] } : nil }
        let accel = w.accel.map { [$0.x, $0.y, $0.z] }
        let gated = try JSONEncoder().encode(NativeWindow(sampleRateHz: w.sampleRateHz, accel: accel, gyro: gyro,
                                                          classifier: w.source == .watch ? "model" : "rules_only"))
        let rulesOnly = try JSONEncoder().encode(NativeWindow(sampleRateHz: w.sampleRateHz, accel: accel, gyro: nil,
                                                              classifier: "rules_only"))
        return try await Task.detached(priority: .userInitiated) {
            let (final, verdict) = try scoreJSONWithVerdict(gated)
            let rules = try scoreJSON(rulesOnly)
            let decision = switch verdict.classifierStatus {
            case "tremor": "tremor"
            case "not_tremor": "not_tremor"
            case "not_sure": "not_sure"
            case "quality_refused": "quality"
            default: "rules_only"
            }
            return (final, ModelDecision(patientId: w.patientId, startedAt: w.startedAt, source: w.source.rawValue,
                                         decision: decision, probability: verdict.probability,
                                         modelVersion: verdict.modelVersion, rulesStatus: rules.status,
                                         rulesReason: rules.reason, rulesScore: rules.tremorScore,
                                         finalStatus: final.status, finalReason: final.reason,
                                         finalScore: final.tremorScore))
        }.value
    }

    private static func scoreJSONWithVerdict(_ input: Data) throws -> (ScoreResult, NativeVerdict) {
        #if NEUROSENSE
        guard let json = String(data: input, encoding: .utf8) else { throw Failure.unreadable }
        guard let out = json.withCString({ neurosense_score_json_v1($0) }) else { throw Failure.unreadable }
        defer { neurosense_free_json_v1(out) }
        let data = Data(String(cString: out).utf8)
        return (try JSONDecoder().decode(ScoreResult.self, from: data), try JSONDecoder().decode(NativeVerdict.self, from: data))
        #else
        throw Failure.unavailable
        #endif
    }

    /// Scores one window on the phone, off the main thread. Throws only when the scorer can't run or read it;
    /// an unusable window comes back as a normal "insufficient_data" result.
    static func score(_ w: MotionWindow) async throws -> ScoreResult {
        let gyro = w.gyro.flatMap { $0.count == w.accel.count ? $0.map { [$0.x, $0.y, $0.z] } : nil }
        let input = try JSONEncoder().encode(NativeWindow(sampleRateHz: w.sampleRateHz, accel: w.accel.map { [$0.x, $0.y, $0.z] },
                                                          gyro: gyro, classifier: w.source == .watch ? "model" : "rules_only"))
        return try await Task.detached(priority: .userInitiated) { try scoreJSON(input) }.value
    }

    static func scoreJSON(_ input: Data) throws -> ScoreResult {
        #if NEUROSENSE
        guard let json = String(data: input, encoding: .utf8) else { throw Failure.unreadable }
        guard let out = json.withCString({ neurosense_score_json_v1($0) }) else { throw Failure.unreadable }
        defer { neurosense_free_json_v1(out) }
        return try JSONDecoder().decode(ScoreResult.self, from: Data(String(cString: out).utf8))
        #else
        throw Failure.unavailable
        #endif
    }
}
