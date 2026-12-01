// Guardian emergencies and the guardian app's live view (backend GET /v2/patients/{pid}/live; docs/guardian-app.md).
// Plain Foundation and pure functions so `swift test` covers them, and so the Android guardian can be a line-by-line
// port: the models (Kotlin @Serializable), GuardianWatch (what to notify), GuardianText (every string shown).
import Foundation

/// Where the patient's phone was. The backend shows it to guardians only while an emergency is open.
public struct PatientLocation: ContractModel, Equatable, Sendable {
    public var latitude: Double
    public var longitude: Double
    public var accuracyM: Double?
    public var at: Date

    public init(latitude: Double, longitude: Double, accuracyM: Double? = nil, at: Date) {
        self.latitude = latitude; self.longitude = longitude; self.accuracyM = accuracyM; self.at = at
    }

    enum CodingKeys: String, CodingKey, CaseIterable { case latitude, longitude, accuracyM = "accuracy_m", at }
    public static let schemaName = "PatientLocation"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public enum EmergencyState: String, Codable, Sendable {
    case open
    case falseAlarm = "false_alarm"
    case confirmed
    case ended
}

/// About a minute of tremor-like watch windows (the backend's concern rule) opens one for the patient's guardians.
public struct Emergency: ContractModel, Equatable, Sendable, Identifiable {
    public var id: String
    public var patientId: String
    /// Opened by the watch's Simulate page: every screen and notification must say SIMULATED.
    public var simulated: Bool
    public var startedAt: Date
    public var lastSeenAt: Date
    public var tremorWindows: Int
    public var peakScore: Double?
    public var dominantHz: Double?
    public var state: EmergencyState
    /// Only while open.
    public var location: PatientLocation?
    /// "patient", "guardian" or "timeout" (10 quiet minutes).
    public var resolvedBy: String?
    /// A false alarm's cause, e.g. "brushing teeth".
    public var reason: String?
    public var note: String?
    public var resolvedAt: Date?

    public init(id: String, patientId: String, simulated: Bool, startedAt: Date, lastSeenAt: Date, tremorWindows: Int,
                peakScore: Double? = nil, dominantHz: Double? = nil, state: EmergencyState, location: PatientLocation? = nil,
                resolvedBy: String? = nil, reason: String? = nil, note: String? = nil, resolvedAt: Date? = nil) {
        self.id = id; self.patientId = patientId; self.simulated = simulated; self.startedAt = startedAt
        self.lastSeenAt = lastSeenAt; self.tremorWindows = tremorWindows; self.peakScore = peakScore
        self.dominantHz = dominantHz; self.state = state; self.location = location; self.resolvedBy = resolvedBy
        self.reason = reason; self.note = note; self.resolvedAt = resolvedAt
    }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case id, patientId = "patient_id", simulated, startedAt = "started_at", lastSeenAt = "last_seen_at"
        case tremorWindows = "tremor_windows", peakScore = "peak_score", dominantHz = "dominant_hz", state, location
        case resolvedBy = "resolved_by", reason, note, resolvedAt = "resolved_at"
    }
    public static let schemaName = "Emergency"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// The patient says it was not tremor, so their guardians can stand down.
public struct FalseAlarm: ContractModel, Sendable {
    public var reason: String?
    public init(reason: String? = nil) { self.reason = reason }
    enum CodingKeys: String, CodingKey, CaseIterable { case reason }
    public static let schemaName = "FalseAlarm"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// A guardian's answer after checking on the patient: "confirmed" or "false_alarm".
public struct EmergencyAnswer: ContractModel, Sendable {
    public var verdict: String
    public var note: String?
    public init(verdict: String, note: String? = nil) { self.verdict = verdict; self.note = note }
    enum CodingKeys: String, CodingKey, CaseIterable { case verdict, note }
    public static let schemaName = "EmergencyAnswer"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public enum GuardianState: String, Codable, Sendable { case quiet, watching, emergency }

/// Everything the guardian app shows, in one poll.
public struct GuardianLive: ContractModel, Equatable, Sendable {
    public var patientId: String
    public var state: GuardianState
    /// The newest watch window, real or simulated.
    public var reading: TimelinePoint?
    public var readingSimulated: Bool
    /// The model's answer for that window, when the server still has it.
    public var decision: ModelDecision?
    /// The open emergency, else the latest one resolved in the last 30 minutes.
    public var emergency: Emergency?
    /// When the newest real watch window started; nil if none has ever arrived.
    public var watchSeenAt: Date?

    public init(patientId: String, state: GuardianState, reading: TimelinePoint? = nil, readingSimulated: Bool = false,
                decision: ModelDecision? = nil, emergency: Emergency? = nil, watchSeenAt: Date? = nil) {
        self.patientId = patientId; self.state = state; self.reading = reading; self.readingSimulated = readingSimulated
        self.decision = decision; self.emergency = emergency; self.watchSeenAt = watchSeenAt
    }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case patientId = "patient_id", state, reading, readingSimulated = "reading_simulated", decision, emergency
        case watchSeenAt = "watch_seen_at"
    }
    public static let schemaName = "GuardianLive"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

// MARK: - What to notify

/// Something the guardian should be told about, found by comparing polls.
public enum GuardianEvent: Equatable, Sendable {
    case emergencyStarted(Emergency)
    case allClear(Emergency)
}

/// Remembers which emergencies the guardian has been told about, so each start and each "all clear" is announced
/// once, even across app restarts (store `announcedOpen` / `announcedClosed`). A value type with one function: port
/// it as a Kotlin data class.
public struct GuardianWatch: Codable, Equatable, Sendable {
    public var announcedOpen: Set<String>
    public var announcedClosed: Set<String>

    public init(announcedOpen: Set<String> = [], announcedClosed: Set<String> = []) {
        self.announcedOpen = announcedOpen; self.announcedClosed = announcedClosed
    }

    /// The events in this poll that have not been announced yet. An emergency that closed before the guardian ever
    /// saw it open is not announced at all: "all clear" about something they never heard of would only confuse.
    public mutating func events(in live: GuardianLive) -> [GuardianEvent] {
        guard let e = live.emergency else { return [] }
        if e.state == .open {
            guard announcedOpen.insert(e.id).inserted else { return [] }
            return [.emergencyStarted(e)]
        }
        guard announcedOpen.contains(e.id), announcedClosed.insert(e.id).inserted else { return [] }
        return [.allClear(e)]
    }
}

// MARK: - Every string the guardian sees

public enum GuardianText {
    /// The emergency number for a region code: 112 in India and most of Europe.
    public static func emergencyNumber(region: String?) -> String {
        switch region?.uppercased() {
        case "US", "CA": "911"
        case "GB": "999"
        case "AU": "000"
        default: "112"
        }
    }

    public static func time(_ d: Date, _ tz: TimeZone = .current) -> String {
        let f = DateFormatter()
        f.timeZone = tz
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "h:mm a"
        return f.string(from: d)
    }

    public static func place(_ l: PatientLocation) -> String {
        let acc = l.accuracyM.map { " (within \(Int($0.rounded())) m)" } ?? ""
        return String(format: "%.5f, %.5f", l.latitude, l.longitude) + acc
    }

    /// "3 readings, peak 53, 5.0 Hz"
    public static func measures(_ e: Emergency) -> String {
        var parts = ["\(e.tremorWindows) tremor reading\(e.tremorWindows == 1 ? "" : "s")"]
        if let p = e.peakScore { parts.append("peak \(Int(p.rounded())) of 100") }
        if let hz = e.dominantHz { parts.append(String(format: "%.1f Hz", hz)) }
        return parts.joined(separator: ", ")
    }

    /// The notification for an event: (title, body). No diagnosis, and SIMULATED when it is one.
    public static func notification(_ event: GuardianEvent, patientName: String, tz: TimeZone = .current) -> (String, String) {
        switch event {
        case let .emergencyStarted(e):
            let title = (e.simulated ? "SIMULATED · " : "") + "Tremor emergency: \(patientName)"
            let place = e.location.map { "Location: \(place($0))." } ?? "Location not shared."
            let body = "Tremor-like movement since \(time(e.startedAt, tz)) (\(measures(e))). \(place) "
                + "Open Kineon Guardian and check on \(patientName)."
            return (title, body)
        case let .allClear(e):
            return ((e.simulated ? "SIMULATED · " : "") + "All clear: \(patientName)", allClearLine(e, patientName: patientName))
        }
    }

    /// Why an emergency is over, in one sentence.
    public static func allClearLine(_ e: Emergency, patientName: String) -> String {
        switch (e.state, e.resolvedBy) {
        case (.falseAlarm, "patient"):
            return "\(patientName) says it was a false alarm" + (e.reason.map { " (\($0))." } ?? ".")
        case (.falseAlarm, _): return "Marked as a false alarm."
        case (.confirmed, _): return "Marked as tremor. It is in \(patientName)'s history for their doctor."
        case (.ended, _): return "No tremor-like movement for 10 minutes."
        case (.open, _): return "Still going."
        }
    }

    /// The headline on the guardian's home screen.
    public static func headline(_ live: GuardianLive?, patientName: String) -> String {
        guard let live else { return "Connecting…" }
        switch live.state {
        case .emergency: return (live.emergency?.simulated == true ? "SIMULATED · " : "") + "Emergency: check on \(patientName)"
        case .watching: return "Watching \(patientName)"
        case .quiet: return "All quiet"
        }
    }

    public static func detail(_ live: GuardianLive?, patientName: String) -> String {
        guard let live else { return "" }
        switch live.state {
        case .emergency: return "Tremor-like movement for about a minute."
        case .watching: return "Some tremor-like movement just now. Not an emergency yet."
        case .quiet:
            if let e = live.emergency, e.state != .open { return allClearLine(e, patientName: patientName) }
            return live.watchSeenAt == nil ? "No watch readings from \(patientName) yet."
                : "Nothing sustained. Readings arrive about every 10 seconds while \(patientName) wears the watch."
        }
    }

    /// The newest reading, never as a zero: a score, or why there is none.
    public static func reading(_ p: TimelinePoint) -> String {
        switch ScoreDisplay(p.result, source: .watch) {
        case let .score(v, _, _):
            return "Tremor score \(Int(v.rounded())) of 100" + (p.result.dominantHz.map { String(format: " · %.1f Hz", $0) } ?? "")
        case let .notEnoughData(reason): return "Not counted: \(reason)"
        }
    }

    /// How an emergency ended, for the history list.
    public static func outcome(_ e: Emergency, patientName: String) -> String {
        switch (e.state, e.resolvedBy) {
        case (.open, _): return "Open now"
        case (.falseAlarm, "patient"): return "False alarm, said \(patientName)" + (e.reason.map { ": \($0)" } ?? "")
        case (.falseAlarm, _): return "False alarm" + (e.note.map { ": \($0)" } ?? "")
        case (.confirmed, _): return "Tremor confirmed" + (e.note.map { ": \($0)" } ?? "")
        case (.ended, _): return "Ended by itself"
        }
    }

    /// When the watch last sent a reading. After 15 minutes it says why there may be nothing new.
    public static func watchSeen(_ at: Date?, now: Date = .now) -> String {
        guard let at else { return "No watch readings yet" }
        let minutes = Int(now.timeIntervalSince(at) / 60)
        switch minutes {
        case ..<1: return "Watch reading just now"
        case 1..<15: return "Last watch reading \(minutes) min ago"
        case 15..<120: return "No watch reading for \(minutes) min: the watch may be off, charging or away from the phone"
        default: return "No watch reading for \(minutes / 60) h: the watch may be off, charging or away from the phone"
        }
    }

    /// "1 h 25 min", "12 min", "under 1 min"
    public static func duration(minutes: Double) -> String {
        let m = Int(minutes.rounded())
        if m < 1 { return minutes > 0 ? "under 1 min" : "0 min" }
        return m >= 60 ? "\(m / 60) h \(m % 60) min" : "\(m) min"
    }

    /// The model's answer, e.g. "Model: Not tremor · 2% tremor-like · rules 23".
    public static func model(_ d: ModelDecision) -> String {
        let name = switch d.decision {
        case "tremor": "Tremor"
        case "not_tremor": "Not tremor"
        case "not_sure": "Not sure"
        case "quality": "Bad signal"
        default: "Rules only"
        }
        let pct = d.probability.map { " · \(Int(($0 * 100).rounded()))% tremor-like" } ?? ""
        let rules = d.rulesStatus == .ok ? " · rules \(Int((d.rulesScore ?? 0).rounded()))" : ""
        return "Model: \(name)\(pct)\(rules)"
    }
}
