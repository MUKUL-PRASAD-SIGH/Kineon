from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Lang = Literal["en", "hi", "kn"]
Activity = Literal["resting", "walking", "eating", "writing", "brushing", "unknown"]
Status = Literal["ok", "insufficient_data"]


class MotionWindow(BaseModel):
    patient_id: str
    started_at: datetime
    sample_rate_hz: float = Field(gt=0)
    accel: list[tuple[float, float, float]]
    gyro: list[tuple[float, float, float]] | None = None
    heart_rate_bpm: float | None = None
    source: Literal["watch", "phone"] = "watch"


class ScoreResult(BaseModel):
    status: Status
    reason: str | None = None  # why data was refused, when status is insufficient_data
    activity: Activity | None = None
    tremor_score: float | None = None  # 0-100
    band_low: float | None = None
    band_high: float | None = None
    dominant_hz: float | None = None


class DoseEvent(BaseModel):
    taken_at: datetime
    label: str
    tags: list[Literal["caffeine", "stress", "sleep_poor"]] = []


class TimelinePoint(BaseModel):
    at: datetime
    result: ScoreResult


class LivePhoneReading(TimelinePoint):
    sample_rate_hz: float
    sample_count: int


class LivePhoneDay(BaseModel):
    day: date
    windows: int
    scored_windows: int
    average_score: float | None
    min_score: float | None
    max_score: float | None


class Timeline(BaseModel):
    patient_id: str
    illustrative: bool = False  # true for the seeded demo patient
    points: list[TimelinePoint]
    doses: list[DoseEvent]


class Baseline(BaseModel):
    patient_id: str
    median_score: float | None
    typical_hz: float | None
    windows_seen: int


class ReviewItem(BaseModel):
    id: str
    patient_id: str
    at: datetime
    result: ScoreResult


class ReviewVerdict(BaseModel):
    label: Literal["tremor", "not_tremor", "unsure"]
    note: str | None = None


class Report(BaseModel):
    patient_id: str
    summary: str  # written only from computed numbers
    disclaimer: str = "Tracking report, not a diagnosis."
    lang: Lang = "en"


class Consent(BaseModel):
    consent_id: str


class ExportRequest(BaseModel):
    consent_id: str


class VerifyResult(BaseModel):
    valid: bool
    signed_at: datetime | None = None


class CalmEvaluateRequest(BaseModel):
    recent_score: float
    baseline_score: float
    heart_rate_bpm: float | None = None
    baseline_heart_rate_bpm: float | None = None
    manual: bool = False


class CalmDecision(BaseModel):
    trigger: bool
    episode_id: str | None = None  # set when triggered; send it back in CalmOutcome
    reason: str
    tips: list[str] = []
    suggest_contact_clinician: bool = False  # never medicine advice


class CalmOutcome(BaseModel):
    episode_id: str
    tremor_settled: bool
    heart_rate_settled: bool | None = None


# ---- Doctor live link: both sides approve before the phone's readings enter the clinic file.
PatientId = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")]
Text = Annotated[str, Field(max_length=120)]
Phone = Annotated[str, Field(max_length=32)]


class Medication(BaseModel):
    name: Annotated[str, Field(max_length=80)]
    strength: Annotated[str, Field(max_length=40)] = ""
    form: Annotated[str, Field(max_length=20)] = "tablet"
    amount: Annotated[str, Field(max_length=10)] = "1"
    times: list[Annotated[int, Field(ge=0, le=1439)]] = Field(default_factory=list, max_length=12)  # minutes after midnight
    with_food: bool | None = None
    notes: Annotated[str, Field(max_length=1000)] = ""


class CareContact(BaseModel):
    name: Text = ""
    clinic: Text = ""
    phone: Phone = ""


class EmergencyContact(BaseModel):
    name: Text = ""
    relationship: Text = ""
    phone: Phone = ""


class MedicalRecord(BaseModel):
    """What the patient chooses to share. Mirrors the phone's MedicalInfo."""
    birth_date: date | None = None
    sex: Literal["female", "male", "other"] | None = None
    height_cm: Annotated[float, Field(gt=0, lt=300)] | None = None
    weight_kg: Annotated[float, Field(gt=0, lt=500)] | None = None
    blood_type: Annotated[str, Field(max_length=8)] | None = None
    dominant_hand: Literal["left", "right", "both"] | None = None
    diagnosis: Text | None = None
    symptoms_since_year: Annotated[int, Field(ge=1900, le=2100)] | None = None
    diagnosed_year: Annotated[int, Field(ge=1900, le=2100)] | None = None
    affected_side: Literal["left", "right", "both"] | None = None
    symptoms: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=20)
    stage: Annotated[int, Field(ge=1, le=5)] | None = None  # Hoehn and Yahr, as recorded by the neurologist
    has_dbs: bool = False
    dbs_since_year: Annotated[int, Field(ge=1900, le=2100)] | None = None
    medications: list[Medication] = Field(default_factory=list, max_length=30)
    allergies: Annotated[str, Field(max_length=1000)] = ""
    other_conditions: Annotated[str, Field(max_length=1000)] = ""
    neurologist: CareContact = Field(default_factory=CareContact)
    family_doctor: CareContact = Field(default_factory=CareContact)
    emergency_contacts: list[EmergencyContact] = Field(default_factory=list, max_length=5)
    notes: Annotated[str, Field(max_length=2000)] = ""
    updated_at: datetime | None = None


LinkState = Literal["pending", "patient_approved", "active", "revoked", "expired", "locked"]


class LinkRequest(BaseModel):
    patient_id: PatientId
    doctor_name: Annotated[str, Field(min_length=1, max_length=80)]


class LinkCreated(BaseModel):
    link_id: str
    code: str  # six digits. The doctor reads it to the patient; it is shown once.
    claim_secret: str  # the doctor's dashboard keeps this to poll and confirm
    expires_at: datetime


class LinkApprove(BaseModel):
    patient_id: PatientId
    code: Annotated[str, Field(pattern=r"^\d{6}$")]
    record: MedicalRecord | None = None  # the phone includes its local record when available


class LinkApproved(BaseModel):
    link_id: str
    patient_secret: str  # the phone keeps this to revoke the link or update the shared record


class LinkStatus(BaseModel):
    link_id: str
    patient_id: str
    doctor_name: str
    state: LinkState
    expires_at: datetime


class LinkToken(BaseModel):
    token: str  # bearer token for the live feed, shown once
    expires_at: datetime


# Capture mode (v2): labelled raw windows for model training. Only active when KINEON_CAPTURE_DIR is set.
CaptureLabelName = Literal[
    "rest", "tremor_mimic", "postural_bottle", "brushing", "writing", "stirring",
    "walking", "waving", "typing", "other", "unsure", "none",
]
CODE_PATTERN = r"^[a-z0-9_-]{1,32}$"  # pseudonymous codes such as p01 / s1, never a real name
TremorVariant = Literal["slow_fine", "slow_large", "fast_fine", "fast_large", "during_movement"]


class CaptureLabel(BaseModel):
    patient_id: str = Field(min_length=1, max_length=80)  # the app's patient id whose windows get this label
    participant: str = Field(pattern=CODE_PATTERN)
    session: str = Field(pattern=CODE_PATTERN)
    label: CaptureLabelName
    # Optional look-alike tag for a not-tremor activity, such as "auto_rickshaw" or "electric_toothbrush"
    # (docs/false-positives.md). Not a label: it never changes the class, and it is refused on tremor labels.
    detail: str | None = Field(default=None, pattern=CODE_PATTERN)
    # Optional style of an imitated tremor (only on tremor labels), so the model learns many imitations,
    # not one: slow_fine, slow_large, fast_fine, fast_large, during_movement.
    variant: TremorVariant | None = None
    # Recording conditions, so false-tremor rates can be reported by condition (e.g. loose strap).
    wrist: Literal["left", "right"] | None = None
    dominant_hand: bool | None = None
    strap: Literal["snug", "loose"] | None = None

    @model_validator(mode="after")
    def _tags_match_the_class(self):
        tremor = self.label in ("tremor_mimic", "postural_bottle")
        if self.detail is not None and (tremor or self.label in ("none", "unsure")):
            raise ValueError("a look-alike detail can only tag a not-tremor activity label")
        if self.variant is not None and not tremor:
            raise ValueError("a tremor variant can only tag a tremor label")
        return self


class CaptureState(CaptureLabel):
    set_at: datetime
    windows_recorded: int  # windows saved under this label since it was set


class ModelInfo(BaseModel):
    """Which tremor model decides tremor / not tremor / not sure. Without one, the rules in score.py decide."""
    active: bool
    model_version: str | None = None
    kind: str | None = None
    feature_version: int | None = None
    not_tremor_at_or_below: float | None = None
    tremor_at_or_above: float | None = None
    synthetic_data: bool | None = None  # true means the model only proves the pipeline runs
    error: str | None = None  # why KINEON_MODEL was set but not loaded


class ModelDecision(BaseModel):
    """What decided one window: the model's answer and probability next to the rules, for checking a model live.
    Kept in memory for the latest windows of each patient id; not stored, not part of the patient's history."""
    patient_id: str
    started_at: datetime
    source: Literal["watch", "phone"]
    decision: Literal["tremor", "not_tremor", "not_sure", "quality", "rules_only"]
    probability: float | None = None  # the model's tremor probability; None for quality refusals and rules-only
    model_version: str | None = None
    rules_status: Status
    rules_reason: str | None = None
    rules_score: float | None = None
    final_status: Status  # what the app was told
    final_reason: str | None = None
    final_score: float | None = None
    label: str | None = None  # the labeller's label at arrival, in capture mode


# History-aware monitoring (v2): episodes, alerts with a guardian's verdict, personal movement baselines.
CalibrationActivity = Literal["brushing", "writing", "stirring", "walking", "eating", "typing", "waving",
                              "washing", "cooking", "other"]


class CalibrationWindow(BaseModel):
    """One window of a patient's own everyday movement, recorded under normal conditions and observed by someone."""
    activity: CalibrationActivity
    window: MotionWindow


class CalibrationStatus(BaseModel):
    patient_id: str
    windows: dict[str, int]  # activity -> calibration windows stored
    ready: list[str]  # activities with enough windows to be used


class Episode(BaseModel):
    """Sustained tremor-like movement: enough tremor windows close together, above the person's own usual level."""
    started_at: datetime
    ended_at: datetime
    windows: int  # windows in the look-back period
    tremor_windows: int  # of those, scored tremor at or above the threshold
    mean_score: float
    threshold: float  # the score a window needed: max(absolute floor, personal baseline + margin)
    baseline_score: float | None = None


class MonitorStatus(BaseModel):
    patient_id: str
    sustained: bool  # an episode is in progress right now
    concern: bool = False  # about a minute of tremor-like windows: show it, but nobody is called yet
    concern_since: datetime | None = None  # first tremor-like window of that minute
    episode: Episode | None = None
    threshold: float
    baseline_score: float | None = None
    calibrated_activities: list[str]
    open_alerts: int


class DaySummary(BaseModel):
    """One local day of watch readings (app/sense/daily.py). Minutes are window counts times ~10 s."""
    date: date
    worn_minutes: float          # every watch window that arrived
    judged_minutes: float        # passed the quality gate
    tremor_minutes: float        # confirmed tremor
    possible_tremor_minutes: float  # the model was not sure; shown apart, never added to tremor
    tremor_share: float | None = None  # tremor / judged
    median_hz: float | None = None
    median_score: float | None = None
    high_score: float | None = None  # 90th percentile of tremor scores
    worst_hour: int | None = None    # local hour (0-23) with the most tremor
    hourly_tremor_minutes: list[float]  # 24 values, local hours
    tremor_bouts: int
    longest_bout_minutes: float
    alerts: int


class DailySummary(BaseModel):
    patient_id: str
    tz_offset_minutes: int
    illustrative: bool = False
    days: list[DaySummary]  # newest first


AlertState = Literal["open", "tremor_confirmed", "false_positive", "unsure"]


class Alert(BaseModel):
    id: str
    patient_id: str
    started_at: datetime
    ended_at: datetime
    tremor_windows: int
    mean_score: float
    threshold: float
    status: AlertState
    cause: str | None = None  # for a false positive: what it really was, e.g. brushing, auto_rickshaw
    note: str | None = None  # free text for the doctor
    medication_note: str | None = None  # e.g. "dose taken late"
    reported_by: Literal["guardian", "patient"] | None = None
    resolved_at: datetime | None = None


class AlertVerdict(BaseModel):
    verdict: Literal["tremor_confirmed", "false_positive", "unsure"]
    cause: str | None = Field(default=None, pattern=CODE_PATTERN)
    note: str | None = Field(default=None, max_length=500)
    medication_note: str | None = Field(default=None, max_length=300)
    reported_by: Literal["guardian", "patient"] = "guardian"

    @model_validator(mode="after")
    def _cause_only_for_false_positive(self):
        if self.cause is not None and self.verdict != "false_positive":
            raise ValueError("a cause is only recorded for a false positive")
        return self


# Guided tremor exam (v2): the clinical bedside tasks, measured with the watch.
ExamCondition = Literal["rest", "posture", "kinetic", "loaded", "tapping"]


class ExamRequest(BaseModel):
    windows: dict[ExamCondition, list[MotionWindow]]  # at least one window per condition that was done
    tapping_hz: float | None = Field(default=None, gt=0, le=12)  # the rate the other hand tapped at


class ExamConditionResult(BaseModel):
    condition: ExamCondition
    windows_used: int
    present: bool  # a clear tremor-band rhythm above the noise floor
    dominant_hz: float | None = None
    tremor_rms_g: float | None = None
    displacement_cm: float | None = None  # estimated peak-to-peak displacement at the wrist
    constancy_pct: float | None = None  # share of 2 s segments with a clear rhythm
    amplitude_band_estimate: int | None = None  # 0-4 on MDS-UPDRS 3.15-3.17 cut-offs; an estimate, not a rating
    refused: list[str] = []  # quality reasons for windows that could not be used


class ExamProfile(BaseModel):
    patient_id: str
    conditions: list[ExamConditionResult]
    activation: Literal["rest_predominant", "action_predominant", "rest_and_action", "none_detected", "incomplete"]
    load_frequency_shift_hz: float | None = None
    load_amplitude_ratio: float | None = None
    entrains_to_tapping: bool | None = None
    observations: list[str]  # plain-language findings for the clinician
    disclaimer: str


# Sign-in for patients, guardians and doctors (v2, app/auth.py)
Role = Literal["patient", "guardian", "doctor"]


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)
    role: Role
    patient_id: str | None = Field(default=None, min_length=1, max_length=80)  # required for a patient account
    display_name: str | None = Field(default=None, min_length=1, max_length=80)  # e.g. "Dr A. Rao, City Clinic"

    @model_validator(mode="after")
    def _patient_id_matches_role(self):
        if (self.role == "patient") != (self.patient_id is not None):
            raise ValueError("a patient account needs its patient_id; guardian and doctor accounts have none")
        return self


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class Account(BaseModel):
    id: str
    email: str
    role: Role
    patient_id: str | None = None  # for a patient
    patients: list[str] = []  # for a guardian: linked patients; for a doctor: patients sharing with them now
    display_name: str | None = None


class AuthSession(BaseModel):
    token: str  # bearer token, shown once
    expires_at: datetime
    account: Account


class GuardianInvite(BaseModel):
    code: str  # 8 characters, single use, give it to the guardian
    expires_at: datetime


class GuardianLinkRequest(BaseModel):
    code: str = Field(min_length=8, max_length=12)


class GuardianInfo(BaseModel):
    id: str
    email: str
    linked_at: datetime


class DoctorInviteRequest(BaseModel):
    access_days: int = Field(90, ge=1, le=365)  # how long the doctor may see the data after linking
    share_record: bool = True  # include the medical record (diagnosis, medicines, emergency contacts)


class DoctorInvite(BaseModel):
    code: str  # 8 characters, single use within 24 h; the patient gives it to their doctor
    expires_at: datetime  # when the code stops working
    access_days: int
    share_record: bool
    consent: str  # what the patient agrees to, shown before they hand over the code


class DoctorLinkRequest(BaseModel):
    code: str = Field(min_length=8, max_length=12)


class DoctorShare(BaseModel):
    """A doctor who can see this patient's data now (shown to the patient and their guardians)."""
    doctor_id: str
    email: str
    display_name: str | None = None
    granted_at: datetime
    expires_at: datetime
    share_record: bool


class DoctorPatient(BaseModel):
    """One patient on a doctor's list: the share and a quick look at today."""
    patient_id: str
    granted_at: datetime
    expires_at: datetime
    share_record: bool
    guardians: int
    open_alerts: int
    concern: bool
    sustained: bool
    last_reading_at: datetime | None = None
    tremor_minutes_today: float | None = None  # UTC day


class PushTokenRequest(BaseModel):
    platform: Literal["apns", "fcm"]
    token: str = Field(min_length=10, max_length=4096)


class ClinicalCaseSource(BaseModel):
    dataset: str
    citation: str
    licence: str
    url: str


class ClinicalCase(BaseModel):
    """A real patient's recorded watch data from a public clinical dataset (app/clinical.py)."""
    id: str
    title: str
    person: str  # who was recorded, as the dataset describes them (no names)
    description: str
    source: ClinicalCaseSource
    windows: int
    duration_s: float
    clinician_tremor_windows: int  # windows a clinician graded as tremor


class ClinicalReplayRequest(BaseModel):
    case_id: str = Field(min_length=1, max_length=80)
    seconds_between: float = Field(10.0, ge=0.0, le=10.0)  # 10 = real time, as the watch sends windows


class ClinicalReplay(BaseModel):
    patient_id: str
    case: ClinicalCase
    label: str  # show this on screen while the replay's readings are visible
    running: bool
    played: int
    total: int
    seconds_between: float
    started_at: datetime
    clinician_tremor_played: int  # of the windows played, how many the clinician graded tremor
    current_exercise: str | None = None
    current_clinician_grade: int | None = None  # 0 none, 1 slight, 2 mild; None where not graded
    error: str | None = None


# --- Guardian emergencies (app/main.py `_watch_emergency`; docs/guardian-app.md). About a minute of tremor-like watch
# windows (the same rule as MonitorStatus.concern) opens an emergency for the patient's guardians, with the patient's
# location if they share it. The patient can call it a false alarm; a guardian can answer it.

class PatientLocation(BaseModel):
    """Where the patient's phone was. Guardians only see it while an emergency is open."""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0)
    at: datetime


EmergencyState = Literal["open", "false_alarm", "confirmed", "ended"]


class Emergency(BaseModel):
    id: str
    patient_id: str
    simulated: bool  # opened by the watch's Simulate page: screens and notifications must say SIMULATED
    started_at: datetime  # first tremor-like window
    last_seen_at: datetime  # latest tremor-like window
    tremor_windows: int
    peak_score: float | None = None
    dominant_hz: float | None = None
    state: EmergencyState
    location: PatientLocation | None = None  # while open, for the patient and their guardians
    resolved_by: Literal["patient", "guardian", "timeout"] | None = None
    reason: str | None = None  # a false alarm's cause, e.g. "brushing teeth"
    note: str | None = None
    resolved_at: datetime | None = None


class FalseAlarm(BaseModel):
    """The patient says it was not tremor, so their guardians can stand down."""
    reason: str | None = Field(None, max_length=200)


class EmergencyAnswer(BaseModel):
    """A guardian's answer after checking on the patient."""
    verdict: Literal["confirmed", "false_alarm"]
    note: str | None = Field(None, max_length=1000)


GuardianState = Literal["quiet", "watching", "emergency"]


class GuardianLive(BaseModel):
    """Everything the guardian app shows, in one poll (GET /v2/patients/{pid}/live)."""
    patient_id: str
    state: GuardianState  # quiet; watching (some tremor-like windows, not a minute yet); emergency (one is open)
    reading: TimelinePoint | None = None  # the newest watch window, real or simulated
    reading_simulated: bool = False
    decision: ModelDecision | None = None  # the model's answer for that window, when the server still has it
    emergency: Emergency | None = None  # the open one, else the latest resolved in the last 30 min ("All clear")
    watch_seen_at: datetime | None = None  # when the newest real watch window started; None if never


# --- The clinic dashboard (dashboard /clinic): every reading with its ID, and one reading's raw signal.

class DoctorReading(BaseModel):
    """One scored window in a patient's file, with the ID that opens its raw signal."""
    id: int
    at: datetime
    source: Literal["watch", "phone"] | None = None  # None: older readings stored without their signal
    has_raw: bool
    result: ScoreResult


class RawWindow(BaseModel):
    """One reading's raw signal, as the scorer saw it, for a doctor to inspect."""
    id: int
    patient_id: str
    at: datetime
    source: Literal["watch", "phone"]
    sample_rate_hz: float
    accel: list[tuple[float, float, float]]  # g, gravity included
    gyro: list[tuple[float, float, float]] | None = None  # rad/s
    heart_rate_bpm: float | None = None
    result: ScoreResult
    spectrum: list[tuple[float, float]]  # (Hz, power summed over axes) up to 25 Hz, Welch as in the scorer
    model_version: str | None = None
    model_probability: float | None = None  # the deployed model on this window now; None for phone readings
    model_decision: Literal["tremor", "not_tremor", "not_sure", "quality"] | None = None


# --- The visit summary (app/report/visit.py): one page for the doctor before a visit, on screen and exported.

class VisitPeriod(BaseModel):
    """Totals over a stretch of local days. Shares are of judged time (readings that passed the quality checks)."""
    start: date
    end: date
    days_with_readings: int
    worn_minutes_per_day: float | None = None
    judged_minutes_per_day: float | None = None
    tremor_minutes_per_day: float | None = None
    possible_minutes_per_day: float | None = None  # the model was not sure; never added to tremor
    tremor_share: float | None = None  # tremor minutes / judged minutes
    median_hz: float | None = None
    median_score: float | None = None  # of tremor readings, on the uncalibrated 0-100 scale
    emergencies: int = 0
    false_alarms: int = 0


class VisitDay(BaseModel):
    date: date
    worn_minutes: float
    judged_minutes: float
    tremor_minutes: float
    possible_minutes: float


class VisitBin(BaseModel):
    """Share of judged readings that were tremor, in an hour of the day or a half hour after a dose."""
    label: str
    tremor_share: float | None = None
    readings: int


class VisitSummary(BaseModel):
    patient_id: str
    illustrative: bool
    generated_at: datetime
    tz_offset_minutes: int
    period: VisitPeriod
    days: list[VisitDay]  # oldest first
    by_hour: list[VisitBin]  # 24 local hours
    after_dose: list[VisitBin]  # half hours up to 6 h after the most recent dose
    doses: int
    change_date: date | None = None  # a medication change to compare around
    before: VisitPeriod | None = None
    after: VisitPeriod | None = None
    change_in_tremor_share: float | None = None  # relative, after vs before: -0.35 is 35% less tremor time
    findings: list[str]  # plain sentences computed from the numbers above; observations, never a diagnosis
    caveats: list[str]
