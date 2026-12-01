// Sign-in, guardians and alerts (backend /v2: app/auth.py, app/sense/history.py). Twin of the Kotlin models in
// android/core Models.kt. Every model lists its wire keys, checked against contracts/openapi.json by ContractTests.
import Foundation

public enum AccountRole: String, Codable, Sendable, CaseIterable { case patient, guardian, doctor }

public struct RegisterRequest: ContractModel, Sendable {
    public var email: String
    public var password: String
    public var role: AccountRole
    public var patientId: String?
    public var displayName: String?  // doctors: "Dr A. Rao, City Clinic"

    public init(email: String, password: String, role: AccountRole, patientId: String? = nil, displayName: String? = nil) {
        self.email = email; self.password = password; self.role = role; self.patientId = patientId
        self.displayName = displayName
    }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case email, password, role, patientId = "patient_id", displayName = "display_name"
    }
    public static let schemaName = "RegisterRequest"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct LoginRequest: ContractModel, Sendable {
    public var email: String
    public var password: String

    public init(email: String, password: String) { self.email = email; self.password = password }

    enum CodingKeys: String, CodingKey, CaseIterable { case email, password }
    public static let schemaName = "LoginRequest"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct ServerAccount: ContractModel, Equatable, Sendable {
    public var id: String
    public var email: String
    public var role: AccountRole
    public var patientId: String?
    public var patients: [String]
    public var displayName: String?

    enum CodingKeys: String, CodingKey, CaseIterable {
        case id, email, role, patientId = "patient_id", patients, displayName = "display_name"
    }
    public static let schemaName = "Account"
    public static var wireKeys: [String] { keys(CodingKeys.self) }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        email = try c.decode(String.self, forKey: .email)
        role = try c.decode(AccountRole.self, forKey: .role)
        patientId = try c.decodeIfPresent(String.self, forKey: .patientId)
        patients = try c.decodeIfPresent([String].self, forKey: .patients) ?? []
        displayName = try c.decodeIfPresent(String.self, forKey: .displayName)
    }
}

public struct AuthSession: ContractModel, Sendable {
    public var token: String
    public var expiresAt: Date
    public var account: ServerAccount

    enum CodingKeys: String, CodingKey, CaseIterable { case token, expiresAt = "expires_at", account }
    public static let schemaName = "AuthSession"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct GuardianInvite: ContractModel, Equatable, Sendable {
    public var code: String
    public var expiresAt: Date

    enum CodingKeys: String, CodingKey, CaseIterable { case code, expiresAt = "expires_at" }
    public static let schemaName = "GuardianInvite"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct GuardianLinkRequest: ContractModel, Sendable {
    public var code: String
    public init(code: String) { self.code = code }

    enum CodingKeys: String, CodingKey, CaseIterable { case code }
    public static let schemaName = "GuardianLinkRequest"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// The patient's consent to share with a doctor: access for accessDays after the doctor enters the code.
public struct DoctorInviteRequest: ContractModel, Sendable {
    public var accessDays: Int
    public var shareRecord: Bool
    public init(accessDays: Int = 90, shareRecord: Bool = true) { self.accessDays = accessDays; self.shareRecord = shareRecord }

    enum CodingKeys: String, CodingKey, CaseIterable { case accessDays = "access_days", shareRecord = "share_record" }
    public static let schemaName = "DoctorInviteRequest"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct DoctorInvite: ContractModel, Equatable, Sendable {
    public var code: String
    public var expiresAt: Date
    public var accessDays: Int
    public var shareRecord: Bool
    public var consent: String

    enum CodingKeys: String, CodingKey, CaseIterable {
        case code, expiresAt = "expires_at", accessDays = "access_days", shareRecord = "share_record", consent
    }
    public static let schemaName = "DoctorInvite"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// A doctor who can see the patient's data now.
public struct DoctorShare: ContractModel, Equatable, Sendable, Identifiable {
    public var doctorId: String
    public var email: String
    public var displayName: String?
    public var grantedAt: Date
    public var expiresAt: Date
    public var shareRecord: Bool
    public var id: String { doctorId }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case doctorId = "doctor_id", email, displayName = "display_name", grantedAt = "granted_at"
        case expiresAt = "expires_at", shareRecord = "share_record"
    }
    public static let schemaName = "DoctorShare"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct PushTokenRequest: ContractModel, Sendable {
    public var platform: String  // "apns" on iPhone
    public var token: String
    public init(platform: String, token: String) { self.platform = platform; self.token = token }

    enum CodingKeys: String, CodingKey, CaseIterable { case platform, token }
    public static let schemaName = "PushTokenRequest"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public enum AlertState: String, Codable, Sendable, CaseIterable {
    case open
    case tremorConfirmed = "tremor_confirmed"
    case falsePositive = "false_positive"
    case unsure
}

public struct TremorAlert: ContractModel, Identifiable, Equatable, Sendable {
    public var id: String
    public var patientId: String
    public var startedAt: Date
    public var endedAt: Date
    public var tremorWindows: Int
    public var meanScore: Double
    public var threshold: Double
    public var status: AlertState
    public var cause: String?
    public var note: String?
    public var medicationNote: String?
    public var reportedBy: AccountRole?
    public var resolvedAt: Date?

    enum CodingKeys: String, CodingKey, CaseIterable {
        case id, patientId = "patient_id", startedAt = "started_at", endedAt = "ended_at"
        case tremorWindows = "tremor_windows", meanScore = "mean_score", threshold, status, cause, note
        case medicationNote = "medication_note", reportedBy = "reported_by", resolvedAt = "resolved_at"
    }
    public static let schemaName = "Alert"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// A guardian's or patient's answer to an alert. A cause is only sent for a false positive.
public struct AlertVerdict: ContractModel, Sendable {
    public var verdict: AlertState
    public var cause: String?
    public var note: String?
    public var medicationNote: String?
    public var reportedBy: AccountRole

    public init(verdict: AlertState, cause: String? = nil, note: String? = nil, medicationNote: String? = nil,
                reportedBy: AccountRole = .guardian) {
        self.verdict = verdict; self.cause = verdict == .falsePositive ? cause : nil
        self.note = note; self.medicationNote = medicationNote; self.reportedBy = reportedBy
    }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case verdict, cause, note, medicationNote = "medication_note", reportedBy = "reported_by"
    }
    public static let schemaName = "AlertVerdict"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct Episode: ContractModel, Equatable, Sendable {
    public var startedAt: Date
    public var endedAt: Date
    public var windows: Int
    public var tremorWindows: Int
    public var meanScore: Double
    public var threshold: Double
    public var baselineScore: Double?

    enum CodingKeys: String, CodingKey, CaseIterable {
        case startedAt = "started_at", endedAt = "ended_at", windows, tremorWindows = "tremor_windows"
        case meanScore = "mean_score", threshold, baselineScore = "baseline_score"
    }
    public static let schemaName = "Episode"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct MonitorStatus: ContractModel, Equatable, Sendable {
    public var patientId: String
    public var sustained: Bool
    /// About a minute of tremor-like windows: shown, but nobody is called until a long, steady run makes it sustained.
    public var concern: Bool
    public var concernSince: Date?
    public var episode: Episode?
    public var threshold: Double
    public var baselineScore: Double?
    public var calibratedActivities: [String]
    public var openAlerts: Int

    enum CodingKeys: String, CodingKey, CaseIterable {
        case patientId = "patient_id", sustained, concern, concernSince = "concern_since", episode, threshold
        case baselineScore = "baseline_score"
        case calibratedActivities = "calibrated_activities", openAlerts = "open_alerts"
    }
    public static let schemaName = "MonitorStatus"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// One local day of watch readings (backend app/sense/daily.py). Minutes are window counts times about 10 s.
public struct DaySummary: ContractModel, Identifiable, Equatable, Sendable {
    public var date: String  // "yyyy-MM-dd", the patient's local day
    public var wornMinutes: Double
    public var judgedMinutes: Double
    public var tremorMinutes: Double
    public var possibleTremorMinutes: Double  // the model was not sure; shown apart, never added to tremor
    public var tremorShare: Double?
    public var medianHz: Double?
    public var medianScore: Double?
    public var highScore: Double?
    public var worstHour: Int?
    public var hourlyTremorMinutes: [Double]  // 24 values, local hours
    public var tremorBouts: Int
    public var longestBoutMinutes: Double
    public var alerts: Int
    public var id: String { date }

    enum CodingKeys: String, CodingKey, CaseIterable {
        case date, wornMinutes = "worn_minutes", judgedMinutes = "judged_minutes", tremorMinutes = "tremor_minutes"
        case possibleTremorMinutes = "possible_tremor_minutes", tremorShare = "tremor_share", medianHz = "median_hz"
        case medianScore = "median_score", highScore = "high_score", worstHour = "worst_hour"
        case hourlyTremorMinutes = "hourly_tremor_minutes", tremorBouts = "tremor_bouts"
        case longestBoutMinutes = "longest_bout_minutes", alerts
    }
    public static let schemaName = "DaySummary"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct DailySummary: ContractModel, Equatable, Sendable {
    public var patientId: String
    public var tzOffsetMinutes: Int
    public var illustrative: Bool
    public var days: [DaySummary]  // newest first

    enum CodingKeys: String, CodingKey, CaseIterable {
        case patientId = "patient_id", tzOffsetMinutes = "tz_offset_minutes", illustrative, days
    }
    public static let schemaName = "DailySummary"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

public struct ClinicalCaseSource: ContractModel, Equatable, Sendable {
    public var dataset: String
    public var citation: String
    public var licence: String
    public var url: String

    enum CodingKeys: String, CodingKey, CaseIterable { case dataset, citation, licence, url }
    public static let schemaName = "ClinicalCaseSource"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// A real patient's recorded watch data from a public clinical dataset (backend app/clinical.py).
public struct ClinicalCase: ContractModel, Equatable, Sendable {
    public var id: String
    public var title: String
    public var person: String
    public var description: String
    public var source: ClinicalCaseSource
    public var windows: Int
    public var durationS: Double
    public var clinicianTremorWindows: Int

    enum CodingKeys: String, CodingKey, CaseIterable {
        case id, title, person, description, source, windows, durationS = "duration_s"
        case clinicianTremorWindows = "clinician_tremor_windows"
    }
    public static let schemaName = "ClinicalCase"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}

/// A clinical replay playing into this patient's history: the readings are a real patient's, not this watch's.
public struct ClinicalReplay: ContractModel, Equatable, Sendable {
    public var patientId: String
    public var clinicalCase: ClinicalCase
    public var label: String
    public var running: Bool
    public var played: Int
    public var total: Int
    public var secondsBetween: Double
    public var startedAt: Date
    public var clinicianTremorPlayed: Int
    public var currentExercise: String?
    public var currentClinicianGrade: Int?  // 0 none, 1 slight, 2 mild; nil where not graded
    public var error: String?

    enum CodingKeys: String, CodingKey, CaseIterable {
        case patientId = "patient_id", clinicalCase = "case", label, running, played, total, secondsBetween = "seconds_between"
        case startedAt = "started_at", clinicianTremorPlayed = "clinician_tremor_played"
        case currentExercise = "current_exercise", currentClinicianGrade = "current_clinician_grade", error
    }
    public static let schemaName = "ClinicalReplay"
    public static var wireKeys: [String] { keys(CodingKeys.self) }
}
