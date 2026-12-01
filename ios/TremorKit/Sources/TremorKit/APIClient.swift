// Async client for the backend routes the apps use. Only the iPhone calls it; the watch relays through the phone.
// The patient API is intended for a trusted network.
import Foundation

public enum APIError: Error, Equatable, Sendable {
    /// The calm voice is not configured (HTTP 503). Fall back to haptic breathing alone.
    case voiceUnavailable
    case notFound
    case http(status: Int, body: String)
    case notHTTP
}

public struct APIClient: Sendable {
    public let baseURL: URL
    private let session: URLSession
    private let patientDeviceKey: String?

    public init(baseURL: URL, session: URLSession = .shared, patientDeviceKey: String? = nil) {
        self.baseURL = baseURL
        self.session = session
        self.patientDeviceKey = patientDeviceKey
    }

    // MARK: Scoring

    /// Passive watch window.
    public func postWindow(_ w: MotionWindow, uploadId: String? = nil) async throws -> ScoreResult {
        var req = request("POST", "v1/windows")
        req.setValue(uploadId, forHTTPHeaderField: "X-Watch-Upload-Id")
        let (data, _) = try await perform(withBody(req, w))
        return try JSONDecoder.tremor.decode(ScoreResult.self, from: data)
    }

    /// The 30-second phone test. Same scorer as `postWindow`.
    public func postPhoneTest(_ w: MotionWindow) async throws -> ScoreResult {
        try await send("POST", "v1/phone-test", body: w)
    }

    // MARK: Patient data

    public func postDose(patientId: String, _ d: DoseEvent) async throws {
        try await sendNoContent("POST", "v1/patients/\(patientId.pathEscaped)/doses", body: d)
    }

    public func timeline(patientId: String) async throws -> Timeline {
        try await send("GET", "v1/patients/\(patientId.pathEscaped)/timeline")
    }

    public func baseline(patientId: String) async throws -> Baseline {
        try await send("GET", "v1/patients/\(patientId.pathEscaped)/baseline")
    }

    /// The latest windows' model decisions for this patient id, newest first (in memory on the backend).
    public func recentModelDecisions(patientId: String, limit: Int = 10) async throws -> [ModelDecision] {
        var c = URLComponents(url: baseURL.appending(path: "v2/model/recent"), resolvingAgainstBaseURL: false)!
        c.queryItems = [URLQueryItem(name: "patient_id", value: patientId), URLQueryItem(name: "limit", value: String(limit))]
        var req = URLRequest(url: c.url!)
        req.httpMethod = "GET"
        req.timeoutInterval = 15
        req.setValue(patientDeviceKey, forHTTPHeaderField: "X-Patient-Device-Key")
        let (data, _) = try await perform(req)
        return try JSONDecoder.tremor.decode([ModelDecision].self, from: data)
    }

    // MARK: Consent

    public func giveConsent(patientId: String) async throws -> Consent {
        try await send("POST", "v1/patients/\(patientId.pathEscaped)/consent")
    }

    public func withdrawConsent(patientId: String, consentId: String) async throws {
        try await sendNoContent("DELETE", "v1/patients/\(patientId.pathEscaped)/consent/\(consentId.pathEscaped)")
    }

    public struct ApprovedLink: ContractModel, Sendable {
        public let linkId: String
        public let patientSecret: String

        enum CodingKeys: String, CodingKey, CaseIterable {
            case linkId = "link_id", patientSecret = "patient_secret"
        }
        public static let schemaName = "LinkApproved"
        public static var wireKeys: [String] { keys(CodingKeys.self) }
    }

    private struct LinkApproval<Record: Encodable>: Encodable {
        let patientId: String
        let code: String
        let record: Record?
    }

    public func approveLink<Record: Encodable & Sendable>(patientId: String, code: String, record: Record?) async throws -> ApprovedLink {
        let body = LinkApproval(patientId: patientId, code: code, record: record)
        let req = try withSharingBody(request("POST", "v1/links/approve"), body)
        let (data, _) = try await perform(req)
        return try JSONDecoder.tremor.decode(ApprovedLink.self, from: data)
    }

    public func updateLinkRecord<Record: Encodable & Sendable>(linkId: String, patientSecret: String, record: Record) async throws {
        var req = request("PUT", "v1/links/\(linkId.pathEscaped)/record")
        req.setValue(patientSecret, forHTTPHeaderField: "X-Patient-Secret")
        _ = try await perform(withSharingBody(req, record))
    }

    public func revokeLink(linkId: String, patientSecret: String) async throws {
        var req = request("DELETE", "v1/links/\(linkId.pathEscaped)")
        req.setValue(patientSecret, forHTTPHeaderField: "X-Patient-Secret")
        _ = try await perform(req)
    }

    // MARK: Calm Mode

    public func evaluateCalm(patientId: String, _ r: CalmEvaluateRequest) async throws -> CalmDecision {
        try await send("POST", "v1/patients/\(patientId.pathEscaped)/calm/evaluate", body: r)
    }

    public func postCalmOutcome(patientId: String, _ o: CalmOutcome) async throws {
        try await sendNoContent("POST", "v1/patients/\(patientId.pathEscaped)/calm/outcome", body: o)
    }

    /// MP3 audio of the breathing guide. Throws `.voiceUnavailable` when the server has no voice key.
    public func calmScript(lang: Lang) async throws -> Data {
        var c = URLComponents(url: baseURL.appending(path: "v1/calm/script"), resolvingAgainstBaseURL: false)!
        c.queryItems = [URLQueryItem(name: "lang", value: lang.rawValue)]
        var req = URLRequest(url: c.url!)
        req.httpMethod = "GET"
        let (data, _) = try await perform(req)
        return data
    }

    // MARK: Sign-in, guardians and alerts (/v2). `token` is the bearer token from register or login.

    public func register(_ r: RegisterRequest) async throws -> AuthSession {
        try await send("POST", "v2/auth/register", body: r)
    }

    public func login(email: String, password: String) async throws -> AuthSession {
        try await send("POST", "v2/auth/login", body: LoginRequest(email: email, password: password))
    }

    public func me(token: String) async throws -> ServerAccount {
        let (data, _) = try await perform(bearer(request("GET", "v2/auth/me"), token))
        return try JSONDecoder.tremor.decode(ServerAccount.self, from: data)
    }

    public func logout(token: String) async throws {
        _ = try await perform(bearer(request("POST", "v2/auth/logout"), token))
    }

    /// The patient creates a one-time code (24 h) for a guardian.
    public func inviteGuardian(token: String, patientId: String) async throws -> GuardianInvite {
        let (data, _) = try await perform(bearer(request("POST", "v2/patients/\(patientId.pathEscaped)/guardian-invites"), token))
        return try JSONDecoder.tremor.decode(GuardianInvite.self, from: data)
    }

    /// The guardian enters the patient's code. Returns the guardian's account with the linked patients.
    public func linkPatient(token: String, code: String) async throws -> ServerAccount {
        let (data, _) = try await perform(bearer(withBody(request("POST", "v2/guardian/links"), GuardianLinkRequest(code: code)), token))
        return try JSONDecoder.tremor.decode(ServerAccount.self, from: data)
    }

    /// The patient's consent to share with a doctor: a one-time code (24 h); access lasts the days chosen.
    public func inviteDoctor(token: String, patientId: String, _ r: DoctorInviteRequest) async throws -> DoctorInvite {
        let (data, _) = try await perform(bearer(withBody(request("POST", "v2/patients/\(patientId.pathEscaped)/doctor-invites"), r), token))
        return try JSONDecoder.tremor.decode(DoctorInvite.self, from: data)
    }

    /// Doctors who can see the patient's data now (the patient and their guardians may ask).
    public func doctors(token: String, patientId: String) async throws -> [DoctorShare] {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/doctors"), token))
        return try JSONDecoder.tremor.decode([DoctorShare].self, from: data)
    }

    public func stopSharing(token: String, patientId: String, doctorId: String) async throws {
        _ = try await perform(bearer(request("DELETE", "v2/patients/\(patientId.pathEscaped)/doctors/\(doctorId.pathEscaped)"), token))
    }

    public func alerts(token: String, patientId: String) async throws -> [TremorAlert] {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/alerts"), token))
        return try JSONDecoder.tremor.decode([TremorAlert].self, from: data)
    }

    public func monitorStatus(token: String, patientId: String) async throws -> MonitorStatus {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/status"), token))
        return try JSONDecoder.tremor.decode(MonitorStatus.self, from: data)
    }

    /// The latest scored live phone window for the linked patient, or nil (the server answers JSON null) when none yet.
    /// 403 means live phone sharing is not enabled for this pairing.
    public func latestLivePhoneReading(token: String, patientId: String) async throws -> LivePhoneReading? {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/live-phone-reading"), token))
        return try JSONDecoder.tremor.decode(LivePhoneReading?.self, from: data)
    }

    /// Daily phone score summaries: four calendar months, or (illustrative) synthetic preview days.
    public func livePhoneTrends(token: String, patientId: String, illustrative: Bool = false) async throws -> [LivePhoneDay] {
        let path = illustrative ? "v2/patients/\(patientId.pathEscaped)/illustrative-live-phone-trends"
            : "v2/patients/\(patientId.pathEscaped)/live-phone-trends"
        var req = bearer(request("GET", path), token)
        if !illustrative, var c = URLComponents(url: req.url!, resolvingAgainstBaseURL: false) {
            c.queryItems = [URLQueryItem(name: "months", value: "true")]
            req.url = c.url
        }
        let (data, _) = try await perform(req)
        return try JSONDecoder.tremor.decode([LivePhoneDay].self, from: data)
    }

    public func answerAlert(token: String, alertId: String, _ v: AlertVerdict) async throws -> TremorAlert {
        let (data, _) = try await perform(bearer(withBody(request("POST", "v2/alerts/\(alertId.pathEscaped)/verdict"), v), token))
        return try JSONDecoder.tremor.decode(TremorAlert.self, from: data)
    }

    // Guardian live view and emergencies (Guardian.swift, docs/guardian-app.md)

    /// Is a Kineon server answering at this address? (GET /v2/model, which needs no sign-in.)
    public func checkReachable() async throws {
        _ = try await perform(request("GET", "v2/model"))
    }

    /// The guardian app's one poll: newest watch reading, the model's answer, quiet / watching / emergency.
    public func guardianLive(token: String, patientId: String) async throws -> GuardianLive {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/live"), token))
        return try JSONDecoder.tremor.decode(GuardianLive.self, from: data)
    }

    /// The patient's watch windows of the last `hours` (at most 24), oldest first. Never simulated ones.
    public func readings(token: String, patientId: String, hours: Double = 6) async throws -> [TimelinePoint] {
        var req = request("GET", "v2/patients/\(patientId.pathEscaped)/readings")
        req.url = req.url?.appending(queryItems: [URLQueryItem(name: "hours", value: String(hours))])
        let (data, _) = try await perform(bearer(req, token))
        return try JSONDecoder.tremor.decode([TimelinePoint].self, from: data)
    }

    public func emergencies(token: String, patientId: String) async throws -> [Emergency] {
        let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/emergencies"), token))
        return try JSONDecoder.tremor.decode([Emergency].self, from: data)
    }

    /// The patient's phone, while they share it. Guardians see it only during an open emergency.
    public func shareLocation(token: String, patientId: String, _ location: PatientLocation) async throws {
        _ = try await perform(bearer(withBody(request("POST", "v2/patients/\(patientId.pathEscaped)/location"), location), token))
    }

    /// The patient: it was not tremor. Their guardians see "All clear" straight away.
    public func falseAlarm(token: String, emergencyId: String, reason: String?) async throws -> Emergency {
        let (data, _) = try await perform(bearer(withBody(request("POST", "v2/emergencies/\(emergencyId.pathEscaped)/false-alarm"),
                                                          FalseAlarm(reason: reason)), token))
        return try JSONDecoder.tremor.decode(Emergency.self, from: data)
    }

    /// A guardian's answer after checking on the patient.
    public func answerEmergency(token: String, emergencyId: String, _ answer: EmergencyAnswer) async throws -> Emergency {
        let (data, _) = try await perform(bearer(withBody(request("POST", "v2/emergencies/\(emergencyId.pathEscaped)/answer"),
                                                          answer), token))
        return try JSONDecoder.tremor.decode(Emergency.self, from: data)
    }

    /// Register this iPhone for alert pushes (an APNs device token, hex). Needs the paid Apple Developer Program.
    public func registerPushToken(token: String, deviceToken: String) async throws {
        _ = try await perform(bearer(withBody(request("POST", "v2/auth/me/push-tokens"),
                                              PushTokenRequest(platform: "apns", token: deviceToken)), token))
    }

    /// Daily totals for the last `days` days, newest first, with local days from the phone's time zone.
    public func daily(token: String, patientId: String, days: Int = 14,
                      tzOffsetMinutes: Int = TimeZone.current.secondsFromGMT() / 60) async throws -> DailySummary {
        var req = request("GET", "v2/patients/\(patientId.pathEscaped)/daily")
        req.url = req.url?.appending(queryItems: [URLQueryItem(name: "days", value: String(days)),
                                                  URLQueryItem(name: "tz_offset_minutes", value: String(tzOffsetMinutes))])
        let (data, _) = try await perform(bearer(req, token))
        return try JSONDecoder.tremor.decode(DailySummary.self, from: data)
    }

    /// The clinical replay playing into this patient, or nil when there is none (404).
    public func clinicalReplay(token: String, patientId: String) async throws -> ClinicalReplay? {
        do {
            let (data, _) = try await perform(bearer(request("GET", "v2/patients/\(patientId.pathEscaped)/clinical-replay"), token))
            return try JSONDecoder.tremor.decode(ClinicalReplay.self, from: data)
        } catch APIError.notFound {
            return nil
        }
    }

    private func bearer(_ req: URLRequest, _ token: String) -> URLRequest {
        var req = req
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        return req
    }

    // MARK: Plumbing

    private func request(_ method: String, _ path: String) -> URLRequest {
        var req = URLRequest(url: baseURL.appending(path: path))
        req.httpMethod = method
        req.timeoutInterval = 15
        req.setValue(patientDeviceKey, forHTTPHeaderField: "X-Patient-Device-Key")
        return req
    }

    private func send<R: Decodable>(_ method: String, _ path: String) async throws -> R {
        let (data, _) = try await perform(request(method, path))
        return try JSONDecoder.tremor.decode(R.self, from: data)
    }

    private func send<B: Encodable, R: Decodable>(_ method: String, _ path: String, body: B) async throws -> R {
        let (data, _) = try await perform(withBody(request(method, path), body))
        return try JSONDecoder.tremor.decode(R.self, from: data)
    }

    private func sendNoContent(_ method: String, _ path: String) async throws {
        _ = try await perform(request(method, path))
    }

    private func sendNoContent<B: Encodable>(_ method: String, _ path: String, body: B) async throws {
        _ = try await perform(withBody(request(method, path), body))
    }

    private func withBody<B: Encodable>(_ req: URLRequest, _ body: B) throws -> URLRequest {
        try withBody(req, body, encoder: .tremor)
    }

    private func withSharingBody<B: Encodable>(_ req: URLRequest, _ body: B) throws -> URLRequest {
        let encoder = JSONEncoder.tremor
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return try withBody(req, body, encoder: encoder)
    }

    private func withBody<B: Encodable>(_ req: URLRequest, _ body: B, encoder: JSONEncoder) throws -> URLRequest {
        var req = req
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try encoder.encode(body)
        return req
    }

    private func perform(_ req: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, resp) = try await session.data(for: req)
        guard let http = resp as? HTTPURLResponse else { throw APIError.notHTTP }
        switch http.statusCode {
        case 200..<300: return (data, http)
        case 404: throw APIError.notFound
        case 503: throw APIError.voiceUnavailable
        default: throw APIError.http(status: http.statusCode, body: String(decoding: data, as: UTF8.self))
        }
    }
}

extension String {
    var pathEscaped: String { addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(["/"])) ?? self }
}
