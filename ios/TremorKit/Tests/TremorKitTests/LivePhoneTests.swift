// Live phone readings and trends for a guardian (twin of Android GuardianApiTest), plus the patient's own daily
// summaries. A stub URLProtocol stands in for the backend, so no network is used.
import Foundation
import Testing
@testable import TremorKit

final class StubProtocol: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var responses: [String: (Int, String)] = [:]
    nonisolated(unsafe) static var seen: [URLRequest] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        Self.seen.append(request)
        let key = request.url!.path
        let (status, body) = Self.responses[key] ?? (404, #"{"detail":"Not Found"}"#)
        let resp = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil,
                                   headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: resp, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(body.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

private func stubbedClient() -> APIClient {
    let config = URLSessionConfiguration.ephemeral
    config.protocolClasses = [StubProtocol.self]
    return APIClient(baseURL: URL(string: "http://kineon.test")!, session: URLSession(configuration: config))
}

@Suite(.serialized) struct LivePhoneTests {
    @Test func readingDecodesScoresRefusalsAndNull() async throws {
        let api = stubbedClient()
        StubProtocol.responses = ["/v2/patients/p1/live-phone-reading": (200, """
            {"at":"2026-12-01T10:00:00.250000Z","result":{"status":"ok","activity":"resting","tremor_score":42.5,
             "score_low":38.0,"score_high":47.0,"dominant_hz":5.1},"sample_rate_hz":50.0,"sample_count":500}
            """)]
        let r = try #require(try await api.latestLivePhoneReading(token: "t", patientId: "p1"))
        #expect(r.result.tremorScore == 42.5 && r.sampleCount == 500 && r.sampleRateHz == 50)
        #expect(StubProtocol.seen.last?.value(forHTTPHeaderField: "Authorization") == "Bearer t")

        StubProtocol.responses["/v2/patients/p1/live-phone-reading"] = (200, """
            {"at":"2026-12-01T10:00:10Z","result":{"status":"insufficient_data","reason":"voluntary_movement"},
             "sample_rate_hz":49.8,"sample_count":498}
            """)
        let refused = try #require(try await api.latestLivePhoneReading(token: "t", patientId: "p1"))
        #expect(refused.result.status == .insufficientData && refused.result.tremorScore == nil)

        StubProtocol.responses["/v2/patients/p1/live-phone-reading"] = (200, "null")
        #expect(try await api.latestLivePhoneReading(token: "t", patientId: "p1") == nil)
    }

    @Test func forbiddenAndSignedOutAreErrors() async throws {
        let api = stubbedClient()
        StubProtocol.responses = ["/v2/patients/p1/live-phone-reading": (403, #"{"detail":"Live phone sharing is disabled for this pairing"}"#)]
        await #expect(throws: APIError.http(status: 403, body: #"{"detail":"Live phone sharing is disabled for this pairing"}"#)) {
            try await api.latestLivePhoneReading(token: "t", patientId: "p1")
        }
        StubProtocol.responses["/v2/patients/p1/live-phone-reading"] = (401, #"{"detail":"Sign in first"}"#)
        await #expect(throws: APIError.http(status: 401, body: #"{"detail":"Sign in first"}"#)) {
            try await api.latestLivePhoneReading(token: "t", patientId: "p1")
        }
    }

    @Test func trendsAskForMonthsAndIllustrativeUsesItsOwnRoute() async throws {
        let api = stubbedClient()
        let days = #"[{"day":"2026-11-30","windows":3,"scored_windows":2,"average_score":30.0,"min_score":20.0,"max_score":40.0},{"day":"2026-12-01","windows":1,"scored_windows":0,"average_score":null,"min_score":null,"max_score":null}]"#
        StubProtocol.responses = ["/v2/patients/p1/live-phone-trends": (200, days),
                                  "/v2/patients/p1/illustrative-live-phone-trends": (200, "[]")]
        let t = try await api.livePhoneTrends(token: "t", patientId: "p1")
        #expect(t.map(\.day) == ["2026-11-30", "2026-12-01"] && t[1].averageScore == nil)
        #expect(StubProtocol.seen.last?.url?.query == "months=true")
        #expect(try await api.livePhoneTrends(token: "t", patientId: "p1", illustrative: true).isEmpty)
        #expect(StubProtocol.seen.last?.url?.query == nil)
    }

    @Test func summarizeGroupsByUTCDayAndIgnoresRefusals() {
        let f = ISO8601DateFormatter()
        func p(_ at: String, _ score: Double?) -> TimelinePoint {
            TimelinePoint(at: f.date(from: at)!, result: score.map { ScoreResult(status: .ok, tremorScore: $0) }
                ?? ScoreResult(status: .insufficientData, reason: "too_short"))
        }
        let days = LivePhoneDay.summarize([
            p("2026-11-30T23:59:00Z", 20), p("2026-11-30T10:00:00Z", 40), p("2026-12-01T00:01:00Z", nil),
        ])
        #expect(days.map(\.day) == ["2026-11-30", "2026-12-01"])
        #expect(days[0].windows == 2 && days[0].scoredWindows == 2 && days[0].averageScore == 30)
        #expect(days[0].minScore == 20 && days[0].maxScore == 40)
        #expect(days[1].windows == 1 && days[1].scoredWindows == 0 && days[1].averageScore == nil)
    }
}
