// Kotlin mirrors of backend/app/schemas.py, as published in contracts/openapi.json.
// Twin of ios/TremorKit/Sources/TremorKit/Models.swift. Every wire key is an explicit @SerialName, and
// ContractTest compares each model's serial names with its schema, so a backend change that is not
// mirrored here fails `./gradlew :core:test`.
package com.kineon.tremorkit

import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.Instant

@Serializable
enum class Lang { @SerialName("en") EN, @SerialName("hi") HI, @SerialName("kn") KN;
    val wire: String get() = name.lowercase()
}

@Serializable
enum class Activity {
    @SerialName("resting") RESTING,
    @SerialName("walking") WALKING,
    @SerialName("eating") EATING,
    @SerialName("writing") WRITING,
    @SerialName("brushing") BRUSHING,
    @SerialName("unknown") UNKNOWN,
}

@Serializable
enum class ScoreStatus { @SerialName("ok") OK, @SerialName("insufficient_data") INSUFFICIENT_DATA }

@Serializable
enum class Source { @SerialName("watch") WATCH, @SerialName("phone") PHONE }

@Serializable
enum class DoseTag { @SerialName("caffeine") CAFFEINE, @SerialName("stress") STRESS, @SerialName("sleep_poor") SLEEP_POOR }

/** One accelerometer or gyroscope reading. Encoded as `[x, y, z]`. */
@Serializable(with = Vec3Serializer::class)
data class Vec3(val x: Double, val y: Double, val z: Double)

/** Accelerometer samples in g, gravity included. The scorer needs at least 25 Hz and 5 seconds. */
@Serializable
data class MotionWindow(
    @SerialName("patient_id") val patientId: String,
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("sample_rate_hz") val sampleRateHz: Double,
    @SerialName("accel") val accel: List<Vec3>,
    @SerialName("gyro") val gyro: List<Vec3>? = null,
    @SerialName("heart_rate_bpm") val heartRateBpm: Double? = null,
    @SerialName("source") val source: Source = Source.WATCH,
)

/** A scored window. When `status` is INSUFFICIENT_DATA, show "Not enough data" and the reason. Never show zero. */
@Serializable
data class ScoreResult(
    @SerialName("status") val status: ScoreStatus,
    @SerialName("reason") val reason: String? = null,
    @SerialName("activity") val activity: Activity? = null,
    @SerialName("tremor_score") val tremorScore: Double? = null,
    @SerialName("band_low") val bandLow: Double? = null,
    @SerialName("band_high") val bandHigh: Double? = null,
    @SerialName("dominant_hz") val dominantHz: Double? = null,
)

@Serializable
data class DoseEvent(
    @SerialName("taken_at") @Serializable(with = InstantSerializer::class) val takenAt: Instant,
    @SerialName("label") val label: String,
    @SerialName("tags") val tags: List<DoseTag> = emptyList(),
)

@Serializable
data class TimelinePoint(
    @SerialName("at") @Serializable(with = InstantSerializer::class) val at: Instant,
    @SerialName("result") val result: ScoreResult,
)

@Serializable
data class LivePhoneReading(
    @SerialName("at") @Serializable(with = InstantSerializer::class) val at: Instant,
    @SerialName("result") val result: ScoreResult,
    @SerialName("sample_rate_hz") val sampleRateHz: Double? = null,
    @SerialName("sample_count") val sampleCount: Int? = null,
)

@Serializable
data class LivePhoneDay(
    @SerialName("day") val day: String,
    @SerialName("windows") val windows: Int,
    @SerialName("scored_windows") val scoredWindows: Int,
    @SerialName("average_score") val averageScore: Double? = null,
    @SerialName("min_score") val minScore: Double? = null,
    @SerialName("max_score") val maxScore: Double? = null,
)

@Serializable
data class Timeline(
    @SerialName("patient_id") val patientId: String,
    /** True for the seeded demo patient. Show an "Illustrative" note whenever it is set. */
    @SerialName("illustrative") val illustrative: Boolean = false,
    @SerialName("points") val points: List<TimelinePoint> = emptyList(),
    @SerialName("doses") val doses: List<DoseEvent> = emptyList(),
)

@Serializable
data class Baseline(
    @SerialName("patient_id") val patientId: String,
    /** Null until the patient has enough good windows. */
    @SerialName("median_score") val medianScore: Double? = null,
    @SerialName("typical_hz") val typicalHz: Double? = null,
    @SerialName("windows_seen") val windowsSeen: Int,
)

@Serializable
data class CalmEvaluateRequest(
    @SerialName("recent_score") val recentScore: Double,
    @SerialName("baseline_score") val baselineScore: Double,
    @SerialName("heart_rate_bpm") val heartRateBpm: Double? = null,
    @SerialName("baseline_heart_rate_bpm") val baselineHeartRateBpm: Double? = null,
    @SerialName("manual") val manual: Boolean = false,
)

@Serializable
data class CalmDecision(
    @SerialName("trigger") val trigger: Boolean,
    /** Set when `trigger` is true. Send it back in CalmOutcome. */
    @SerialName("episode_id") val episodeId: String? = null,
    @SerialName("reason") val reason: String,
    @SerialName("tips") val tips: List<String> = emptyList(),
    /** Never medicine advice. */
    @SerialName("suggest_contact_clinician") val suggestContactClinician: Boolean = false,
)

@Serializable
data class CalmOutcome(
    @SerialName("episode_id") val episodeId: String,
    @SerialName("tremor_settled") val tremorSettled: Boolean,
    @SerialName("heart_rate_settled") val heartRateSettled: Boolean? = null,
)

@Serializable
data class Consent(@SerialName("consent_id") val consentId: String)

@Serializable
data class Report(
    @SerialName("patient_id") val patientId: String,
    @SerialName("summary") val summary: String,
    @SerialName("disclaimer") val disclaimer: String = "Tracking report, not a diagnosis.",
    @SerialName("lang") val lang: Lang = Lang.EN,
)

/** The phone's half of a live-sharing link. Keep `patientSecret` to update or end the sharing later. */
@Serializable
data class ApprovedLink(
    @SerialName("link_id") val linkId: String,
    @SerialName("patient_secret") val patientSecret: String,
)

// Medical record the patient chooses to attach to a live-sharing link. The phone keeps the original.

@Serializable
data class RecordMedication(
    @SerialName("name") val name: String,
    @SerialName("strength") val strength: String = "",
    @SerialName("form") val form: String = "tablet",
    @SerialName("amount") val amount: String = "1",
    /** Minutes after midnight. */
    @SerialName("times") val times: List<Int> = emptyList(),
    @SerialName("with_food") val withFood: Boolean? = null,
    @SerialName("notes") val notes: String = "",
)

@Serializable
data class RecordCareContact(
    @SerialName("name") val name: String = "",
    @SerialName("clinic") val clinic: String = "",
    @SerialName("phone") val phone: String = "",
)

@Serializable
data class RecordEmergencyContact(
    @SerialName("name") val name: String = "",
    @SerialName("relationship") val relationship: String = "",
    @SerialName("phone") val phone: String = "",
)

@Serializable
data class MedicalRecord(
    /** "yyyy-MM-dd". */
    @SerialName("birth_date") val birthDate: String? = null,
    @SerialName("sex") val sex: String? = null,
    @SerialName("height_cm") val heightCm: Double? = null,
    @SerialName("weight_kg") val weightKg: Double? = null,
    @SerialName("blood_type") val bloodType: String? = null,
    @SerialName("dominant_hand") val dominantHand: String? = null,
    @SerialName("diagnosis") val diagnosis: String? = null,
    @SerialName("symptoms_since_year") val symptomsSinceYear: Int? = null,
    @SerialName("diagnosed_year") val diagnosedYear: Int? = null,
    @SerialName("affected_side") val affectedSide: String? = null,
    @SerialName("symptoms") val symptoms: List<String> = emptyList(),
    @SerialName("stage") val stage: Int? = null,
    @SerialName("has_dbs") val hasDbs: Boolean = false,
    @SerialName("dbs_since_year") val dbsSinceYear: Int? = null,
    @SerialName("medications") val medications: List<RecordMedication> = emptyList(),
    @SerialName("allergies") val allergies: String = "",
    @SerialName("other_conditions") val otherConditions: String = "",
    @SerialName("neurologist") val neurologist: RecordCareContact = RecordCareContact(),
    @SerialName("family_doctor") val familyDoctor: RecordCareContact = RecordCareContact(),
    @SerialName("emergency_contacts") val emergencyContacts: List<RecordEmergencyContact> = emptyList(),
    @SerialName("notes") val notes: String = "",
    @SerialName("updated_at") @Serializable(with = InstantSerializer::class) val updatedAt: Instant? = null,
)

@Serializable
data class LinkApprove(
    @SerialName("patient_id") val patientId: String,
    @SerialName("code") val code: String,
    @SerialName("record") val record: MedicalRecord? = null,
)

/** Every model the app sends or receives, by its schema name in contracts/openapi.json, for ContractTest. */
// Sign-in, guardians and alerts (backend /v2, app/auth.py and app/sense/history.py)

@Serializable
enum class AccountRole { @SerialName("patient") PATIENT, @SerialName("guardian") GUARDIAN, @SerialName("doctor") DOCTOR }

@Serializable
data class RegisterRequest(
    @SerialName("email") val email: String,
    @SerialName("password") val password: String,
    @SerialName("role") val role: AccountRole,
    @SerialName("patient_id") val patientId: String? = null,
    @SerialName("display_name") val displayName: String? = null,
)

@Serializable
data class LoginRequest(@SerialName("email") val email: String, @SerialName("password") val password: String)

@Serializable
data class ServerAccount(
    @SerialName("id") val id: String,
    @SerialName("email") val email: String,
    @SerialName("role") val role: AccountRole,
    @SerialName("patient_id") val patientId: String? = null,
    @SerialName("patients") val patients: List<String> = emptyList(),
    @SerialName("display_name") val displayName: String? = null,
)

@Serializable
data class AuthSession(
    @SerialName("token") val token: String,
    @SerialName("expires_at") @Serializable(with = InstantSerializer::class) val expiresAt: Instant,
    @SerialName("account") val account: ServerAccount,
)

@Serializable
data class GuardianInvite(
    @SerialName("code") val code: String,
    @SerialName("expires_at") @Serializable(with = InstantSerializer::class) val expiresAt: Instant,
)

@Serializable
data class GuardianLinkRequest(@SerialName("code") val code: String)

/** The patient's consent to share with a doctor: access for [accessDays] after the doctor enters the code. */
@Serializable
data class DoctorInviteRequest(
    @SerialName("access_days") val accessDays: Int = 90,
    @SerialName("share_record") val shareRecord: Boolean = true,
)

@Serializable
data class DoctorInvite(
    @SerialName("code") val code: String,
    @SerialName("expires_at") @Serializable(with = InstantSerializer::class) val expiresAt: Instant,
    @SerialName("access_days") val accessDays: Int,
    @SerialName("share_record") val shareRecord: Boolean,
    @SerialName("consent") val consent: String,
)

/** A doctor who can see the patient's data now. */
@Serializable
data class DoctorShare(
    @SerialName("doctor_id") val doctorId: String,
    @SerialName("email") val email: String,
    @SerialName("display_name") val displayName: String? = null,
    @SerialName("granted_at") @Serializable(with = InstantSerializer::class) val grantedAt: Instant,
    @SerialName("expires_at") @Serializable(with = InstantSerializer::class) val expiresAt: Instant,
    @SerialName("share_record") val shareRecord: Boolean,
)

@Serializable
data class PushTokenRequest(@SerialName("platform") val platform: String, @SerialName("token") val token: String)

@Serializable
enum class AlertState {
    @SerialName("open") OPEN,
    @SerialName("tremor_confirmed") TREMOR_CONFIRMED,
    @SerialName("false_positive") FALSE_POSITIVE,
    @SerialName("unsure") UNSURE,
}

@Serializable
data class TremorAlert(
    @SerialName("id") val id: String,
    @SerialName("patient_id") val patientId: String,
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("ended_at") @Serializable(with = InstantSerializer::class) val endedAt: Instant,
    @SerialName("tremor_windows") val tremorWindows: Int,
    @SerialName("mean_score") val meanScore: Double,
    @SerialName("threshold") val threshold: Double,
    @SerialName("status") val status: AlertState,
    @SerialName("cause") val cause: String? = null,
    @SerialName("note") val note: String? = null,
    @SerialName("medication_note") val medicationNote: String? = null,
    @SerialName("reported_by") val reportedBy: AccountRole? = null,
    @SerialName("resolved_at") @Serializable(with = InstantSerializer::class) val resolvedAt: Instant? = null,
)

/** A guardian's or patient's answer to an alert. A cause is only sent for a false positive. */
@Serializable
data class AlertVerdict(
    @SerialName("verdict") val verdict: AlertState,
    @SerialName("cause") val cause: String? = null,
    @SerialName("note") val note: String? = null,
    @SerialName("medication_note") val medicationNote: String? = null,
    @SerialName("reported_by") val reportedBy: AccountRole = AccountRole.GUARDIAN,
)

@Serializable
data class Episode(
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("ended_at") @Serializable(with = InstantSerializer::class) val endedAt: Instant,
    @SerialName("windows") val windows: Int,
    @SerialName("tremor_windows") val tremorWindows: Int,
    @SerialName("mean_score") val meanScore: Double,
    @SerialName("threshold") val threshold: Double,
    @SerialName("baseline_score") val baselineScore: Double? = null,
)

@Serializable
data class MonitorStatus(
    @SerialName("patient_id") val patientId: String,
    @SerialName("sustained") val sustained: Boolean,
    // About a minute of tremor-like windows: shown, but nobody is called until a long, steady run makes it sustained.
    @SerialName("concern") val concern: Boolean = false,
    @SerialName("concern_since") @Serializable(with = InstantSerializer::class) val concernSince: Instant? = null,
    @SerialName("episode") val episode: Episode? = null,
    @SerialName("threshold") val threshold: Double,
    @SerialName("baseline_score") val baselineScore: Double? = null,
    @SerialName("calibrated_activities") val calibratedActivities: List<String> = emptyList(),
    @SerialName("open_alerts") val openAlerts: Int,
)

/** One local day of watch readings (backend app/sense/daily.py). Minutes are window counts times about 10 s. */
@Serializable
data class DaySummary(
    @SerialName("date") val date: String,  // "yyyy-MM-dd", the patient's local day
    @SerialName("worn_minutes") val wornMinutes: Double,
    @SerialName("judged_minutes") val judgedMinutes: Double,
    @SerialName("tremor_minutes") val tremorMinutes: Double,
    @SerialName("possible_tremor_minutes") val possibleTremorMinutes: Double,  // "not sure": shown apart, never added
    @SerialName("tremor_share") val tremorShare: Double? = null,
    @SerialName("median_hz") val medianHz: Double? = null,
    @SerialName("median_score") val medianScore: Double? = null,
    @SerialName("high_score") val highScore: Double? = null,
    @SerialName("worst_hour") val worstHour: Int? = null,
    @SerialName("hourly_tremor_minutes") val hourlyTremorMinutes: List<Double>,
    @SerialName("tremor_bouts") val tremorBouts: Int,
    @SerialName("longest_bout_minutes") val longestBoutMinutes: Double,
    @SerialName("alerts") val alerts: Int,
)

@Serializable
data class DailySummary(
    @SerialName("patient_id") val patientId: String,
    @SerialName("tz_offset_minutes") val tzOffsetMinutes: Int,
    @SerialName("illustrative") val illustrative: Boolean = false,
    @SerialName("days") val days: List<DaySummary>,  // newest first
)

@Serializable
data class ClinicalCaseSource(
    @SerialName("dataset") val dataset: String,
    @SerialName("citation") val citation: String,
    @SerialName("licence") val licence: String,
    @SerialName("url") val url: String,
)

/** A real patient's recorded watch data from a public clinical dataset (backend app/clinical.py). */
@Serializable
data class ClinicalCase(
    @SerialName("id") val id: String,
    @SerialName("title") val title: String,
    @SerialName("person") val person: String,
    @SerialName("description") val description: String,
    @SerialName("source") val source: ClinicalCaseSource,
    @SerialName("windows") val windows: Int,
    @SerialName("duration_s") val durationS: Double,
    @SerialName("clinician_tremor_windows") val clinicianTremorWindows: Int,
)

/** A clinical replay playing into this patient's history: readings are a real patient's, not this watch's. */
@Serializable
data class ClinicalReplay(
    @SerialName("patient_id") val patientId: String,
    @SerialName("case") val case: ClinicalCase,
    @SerialName("label") val label: String,
    @SerialName("running") val running: Boolean,
    @SerialName("played") val played: Int,
    @SerialName("total") val total: Int,
    @SerialName("seconds_between") val secondsBetween: Double,
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("clinician_tremor_played") val clinicianTremorPlayed: Int,
    @SerialName("current_exercise") val currentExercise: String? = null,
    @SerialName("current_clinician_grade") val currentClinicianGrade: Int? = null,
    @SerialName("error") val error: String? = null,
)


// --- Guardian live view and emergencies (GET /v2/patients/{pid}/live). Twin of TremorKit Guardian.swift.

/** Where the patient's phone was. The backend shows it to guardians only while an emergency is open. */
@Serializable
data class PatientLocation(
    @SerialName("latitude") val latitude: Double,
    @SerialName("longitude") val longitude: Double,
    @SerialName("accuracy_m") val accuracyM: Double? = null,
    @SerialName("at") @Serializable(with = InstantSerializer::class) val at: Instant,
)

@Serializable
enum class EmergencyState {
    @SerialName("open") OPEN,
    @SerialName("false_alarm") FALSE_ALARM,
    @SerialName("confirmed") CONFIRMED,
    @SerialName("ended") ENDED,
}

/** About a minute of tremor-like watch windows (the backend's concern rule) opens one for the patient's guardians. */
@Serializable
data class Emergency(
    @SerialName("id") val id: String,
    @SerialName("patient_id") val patientId: String,
    /** Opened by the watch's Simulate page: every screen and notification must say SIMULATED. */
    @SerialName("simulated") val simulated: Boolean,
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("last_seen_at") @Serializable(with = InstantSerializer::class) val lastSeenAt: Instant,
    @SerialName("tremor_windows") val tremorWindows: Int,
    @SerialName("peak_score") val peakScore: Double? = null,
    @SerialName("dominant_hz") val dominantHz: Double? = null,
    @SerialName("state") val state: EmergencyState,
    /** Only while open. */
    @SerialName("location") val location: PatientLocation? = null,
    /** "patient", "guardian" or "timeout" (10 quiet minutes). */
    @SerialName("resolved_by") val resolvedBy: String? = null,
    /** A false alarm's cause, e.g. "brushing teeth". */
    @SerialName("reason") val reason: String? = null,
    @SerialName("note") val note: String? = null,
    @SerialName("resolved_at") @Serializable(with = InstantSerializer::class) val resolvedAt: Instant? = null,
)

/** A guardian's answer after checking on the patient: "confirmed" or "false_alarm". */
@Serializable
data class EmergencyAnswer(
    @SerialName("verdict") val verdict: String,
    @SerialName("note") val note: String? = null,
)

/** The tremor model's answer for one window, next to what the rules alone said. */
@Serializable
data class ModelDecision(
    @SerialName("patient_id") val patientId: String,
    @SerialName("started_at") @Serializable(with = InstantSerializer::class) val startedAt: Instant,
    @SerialName("source") val source: String,
    /** tremor, not_tremor, not_sure, quality or rules_only. */
    @SerialName("decision") val decision: String,
    @SerialName("probability") val probability: Double? = null,
    @SerialName("model_version") val modelVersion: String? = null,
    @SerialName("rules_status") val rulesStatus: ScoreStatus,
    @SerialName("rules_reason") val rulesReason: String? = null,
    @SerialName("rules_score") val rulesScore: Double? = null,
    @SerialName("final_status") val finalStatus: ScoreStatus,
    @SerialName("final_reason") val finalReason: String? = null,
    @SerialName("final_score") val finalScore: Double? = null,
    @SerialName("label") val label: String? = null,
)

@Serializable
enum class GuardianState { @SerialName("quiet") QUIET, @SerialName("watching") WATCHING, @SerialName("emergency") EMERGENCY }

/** Everything the guardian app shows, in one poll. */
@Serializable
data class GuardianLive(
    @SerialName("patient_id") val patientId: String,
    @SerialName("state") val state: GuardianState,
    /** The newest watch window, real or simulated. */
    @SerialName("reading") val reading: TimelinePoint? = null,
    @SerialName("reading_simulated") val readingSimulated: Boolean = false,
    /** The model's answer for that window, when the server still has it. */
    @SerialName("decision") val decision: ModelDecision? = null,
    /** The open emergency, else the latest one resolved in the last 30 minutes. */
    @SerialName("emergency") val emergency: Emergency? = null,
    /** When the newest real watch window started; null if none has ever arrived. */
    @SerialName("watch_seen_at") @Serializable(with = InstantSerializer::class) val watchSeenAt: Instant? = null,
)

val contractModels: Map<String, KSerializer<*>> = mapOf(
    "MotionWindow" to MotionWindow.serializer(),
    "ScoreResult" to ScoreResult.serializer(),
    "DoseEvent" to DoseEvent.serializer(),
    "TimelinePoint" to TimelinePoint.serializer(),
    "Timeline" to Timeline.serializer(),
    "Baseline" to Baseline.serializer(),
    "CalmEvaluateRequest" to CalmEvaluateRequest.serializer(),
    "CalmDecision" to CalmDecision.serializer(),
    "CalmOutcome" to CalmOutcome.serializer(),
    "Consent" to Consent.serializer(),
    "Report" to Report.serializer(),
    "LinkApproved" to ApprovedLink.serializer(),
    "LinkApprove" to LinkApprove.serializer(),
    "MedicalRecord" to MedicalRecord.serializer(),
    "Medication" to RecordMedication.serializer(),
    "CareContact" to RecordCareContact.serializer(),
    "EmergencyContact" to RecordEmergencyContact.serializer(),
    "RegisterRequest" to RegisterRequest.serializer(),
    "LoginRequest" to LoginRequest.serializer(),
    "Account" to ServerAccount.serializer(),
    "AuthSession" to AuthSession.serializer(),
    "GuardianInvite" to GuardianInvite.serializer(),
    "GuardianLinkRequest" to GuardianLinkRequest.serializer(),
    "DoctorInviteRequest" to DoctorInviteRequest.serializer(),
    "DoctorInvite" to DoctorInvite.serializer(),
    "DoctorShare" to DoctorShare.serializer(),
    "PushTokenRequest" to PushTokenRequest.serializer(),
    "Alert" to TremorAlert.serializer(),
    "AlertVerdict" to AlertVerdict.serializer(),
    "Episode" to Episode.serializer(),
    "MonitorStatus" to MonitorStatus.serializer(),
    "DaySummary" to DaySummary.serializer(),
    "DailySummary" to DailySummary.serializer(),
    "ClinicalCaseSource" to ClinicalCaseSource.serializer(),
    "ClinicalCase" to ClinicalCase.serializer(),
    "ClinicalReplay" to ClinicalReplay.serializer(),
    "PatientLocation" to PatientLocation.serializer(),
    "Emergency" to Emergency.serializer(),
    "EmergencyAnswer" to EmergencyAnswer.serializer(),
    "ModelDecision" to ModelDecision.serializer(),
    "GuardianLive" to GuardianLive.serializer(),
)
