import collections
import hashlib
import hmac
import os
import secrets
import statistics
import threading
from datetime import UTC, date, datetime, timedelta
from math import sin

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import Response

from app import auth as authz
from app import clinical
from app.calm import decide
from app.capture import Capture
from app.notify import Notifier
from app.observability import METRICS_PATH, ObservabilitySnapshot, ObserveRequests, RequestMetrics
from app.report import visit
from app.report.render import chart_png, csv_bytes, pdf_bytes
from app.report.visit_render import daily_csv, visit_html, visit_pdf
from app.report.summary import DISCLAIMER, compute, summary_text
from app.trust.signing import Signer
from app.voice.calm import VoiceFailed, VoiceUnavailable, synthesize
from app.sense import daily, exam, history, personal
import numpy as np
from scipy.signal import detrend

from app.sense.features import FEATURE_NAMES, extract
from app.sense.features import _spectrum as feature_spectrum
from app.sense.model_gate import load_gate
from app.sense.score import QUALITY_REASONS, score_window
from app.store.db import Store
from app.twin.baseline import compute_baseline
from app.schemas import (
    Account, Alert, AlertVerdict, AuthSession, Baseline, CalibrationStatus, CalibrationWindow, CalmDecision,
    CalmEvaluateRequest, DailySummary, DoctorInvite, DoctorInviteRequest, DoctorLinkRequest, DoctorPatient,
    DoctorReading, DoctorShare, VisitSummary, Emergency, EmergencyAnswer, FalseAlarm, RawWindow, GuardianInfo, GuardianInvite, GuardianLinkRequest,
    GuardianLive, LoginRequest, PatientLocation, PushTokenRequest,
    RegisterRequest,
    CalmOutcome, CaptureLabel, CaptureState, ClinicalCase, ClinicalReplay, ClinicalReplayRequest, DoseEvent,
    ExamProfile, ExamRequest, MonitorStatus,
    Consent, ExportRequest, Lang, MotionWindow, Report, ReviewItem, ReviewVerdict,
    LinkApprove, LinkApproved, LinkCreated, LinkRequest, LinkStatus, LinkToken, LivePhoneDay, LivePhoneReading,
    MedicalRecord, ModelDecision, ModelInfo,
    ScoreResult, Timeline, TimelinePoint, VerifyResult,
)

app = FastAPI(title="TremorTrack+ API", version="0.1.0")
app.state.request_metrics = RequestMetrics()
app.add_middleware(ObserveRequests)
store = Store(os.environ.get("KINEON_DB", "kineon.sqlite3"))
signer = Signer(os.environ.get("KINEON_SIGNING_KEY", "data/signing_key.pem"))
capture = Capture(os.environ.get("KINEON_CAPTURE_DIR"))  # off unless set: raw labelled windows for training
gate, gate_error = load_gate(os.environ.get("KINEON_MODEL"))  # off unless set: trained tremor model
# Latest model decisions per patient id, for checking a model live (labeller page, the app's Model check card).
RECENT_DECISIONS = 50
_recent: dict[str, collections.deque] = collections.defaultdict(lambda: collections.deque(maxlen=RECENT_DECISIONS))
_recent_lock = threading.Lock()
notifier = Notifier()  # pushes to guardians when APNs / FCM keys are set; otherwise logs
# The watch's "Simulated tremor" demo posts under this prefix. Those windows are scored and returned, nothing more:
# never stored, captured for training, calibrated against or monitored for alerts.
SIMULATED_PREFIX = "simulated-"
# Guardian emergencies (docs/guardian-app.md). One opens on the same rule as MonitorStatus.concern: 3 tremor-like
# windows within 60 s. A simulated window posted as "simulated-<patient id>" counts for that patient, kept in memory
# only, and its emergency is flagged simulated.
# shortcut: the timings below were chosen for a demo, not tuned on patients.
EMERGENCY_QUIET_END_S = 600      # an open emergency with no tremor-like window for 10 minutes ends by itself
EMERGENCY_COOLDOWN_S = 600       # after a false alarm or an answer, no new emergency for 10 minutes
EMERGENCY_RECENT_S = 1800        # a resolved emergency stays on the guardian's screen ("All clear") this long
EMERGENCY_HISTORY_S = 86400     # history given to the rule, for the person's usual level
EMERGENCY_STALE_S = 300          # windows older than this when they arrive (a backlog) never open or extend one
LOCATION_MAX_AGE_S = 1800        # an older shared location is not shown
SIMULATED_KEEP = 30              # simulated windows remembered per patient, in memory
_simulated: dict[str, collections.deque] = collections.defaultdict(lambda: collections.deque(maxlen=SIMULATED_KEEP))
_simulated_lock = threading.Lock()


def _known(pid: str) -> None:
    if not store.known(pid):
        raise HTTPException(status_code=404, detail="unknown patient")

# Contract stubs: bodies land in later steps. 501 keeps the schema honest.
_todo = HTTPException(status_code=501, detail="not implemented")


def _timeline(pid: str, *, device_key: str | None = None, archived: bool = False) -> Timeline:
    return Timeline(patient_id=pid, illustrative=store.illustrative(pid),
                    points=store.points(pid, device_hash=_h(device_key) if device_key else None, archived=archived),
                    doses=store.doses(pid))


@app.post("/v1/windows", response_model=ScoreResult)
def post_window(
    w: MotionWindow,
    x_watch_upload_id: str | None = Header(None, min_length=1, max_length=80),
    x_patient_device_key: str | None = Header(None, min_length=32, max_length=128),
):
    if x_patient_device_key and store.illustrative(w.patient_id):
        raise HTTPException(status_code=403, detail="the illustrative patient cannot receive phone readings")
    if w.patient_id.startswith(SIMULATED_PREFIX):
        r = _score(w)
        owner = w.patient_id[len(SIMULATED_PREFIX):]
        if w.source == "watch" and store.known(owner):  # a simulation for a real patient: their guardians see it
            with _simulated_lock:
                _simulated[owner].append(TimelinePoint(at=w.started_at, result=r))
                points = list(_simulated[owner])
            _watch_emergency(owner, points, simulated=True)
        return r
    r = _score(w)
    store.add_score(w.patient_id, w.started_at, r, watch_upload_id=x_watch_upload_id if w.source == "watch" else None,
                    device_hash=_h(x_patient_device_key) if x_patient_device_key else None, raw=w)
    capture.record(w, route="windows", upload_id=x_watch_upload_id)
    if w.source == "watch":
        _monitor(w.patient_id)
        # Judged at this window's own time (a backlog can arrive after newer windows), with a day of history so the
        # bar is the person's own (usual + 15), as for MonitorStatus.concern: chronic tremor at its usual level is
        # not an emergency.
        recent = [p for p in store.history(w.patient_id, since=w.started_at - timedelta(seconds=EMERGENCY_HISTORY_S))
                  if p.at <= w.started_at]
        _watch_emergency(w.patient_id, recent, simulated=False)
    return r


def _end_quiet_emergencies(pid: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(seconds=EMERGENCY_QUIET_END_S)
    for e in store.emergencies(pid, 5):
        if e.state == "open" and e.last_seen_at < cutoff:
            store.resolve_emergency(e.id, "ended", "timeout")


def _watch_emergency(pid: str, points: list[TimelinePoint], *, simulated: bool) -> None:
    """After each watch window: open an emergency on about a minute of tremor-like windows, or extend the open one."""
    _end_quiet_emergencies(pid)
    if not points:
        return
    now = max(p.at for p in points)
    if now < datetime.now(UTC) - timedelta(seconds=EMERGENCY_STALE_S):
        return  # a backlog: whatever happened is long over, so the guardian is not woken for it
    bar = history.concern_bar(points, now)
    latest_like = history.tremor_like(max(points, key=lambda p: p.at), bar)
    recent = [p for p in points if p.at >= now - timedelta(seconds=history.CONCERN_LOOKBACK_S)]
    scored = [p.result for p in recent if p.result.status == "ok" and p.result.tremor_score is not None]
    peak = max((r.tremor_score for r in scored), default=None)
    hz = statistics.median([r.dominant_hz for r in scored if r.dominant_hz]) if any(r.dominant_hz for r in scored) else None
    mine = [e for e in store.emergencies(pid, 10) if e.simulated == simulated]
    opened = next((e for e in mine if e.state == "open"), None)
    if opened:
        if latest_like:
            store.extend_emergency(opened.id, now, opened.tremor_windows + 1, peak, hz)
        return
    concern = history.find_concern(points, now)
    if concern is None:
        return
    calm_until = datetime.now(UTC) - timedelta(seconds=EMERGENCY_COOLDOWN_S)
    if any(e.resolved_at and e.resolved_at > calm_until and e.resolved_by != "timeout" for e in mine):
        return  # someone just said it was fine: don't alarm the guardian again straight away
    store.add_emergency(pid, simulated, concern.since, now, concern.windows, peak, hz)
    store.add_audit(pid, "emergency_simulated" if simulated else "emergency_opened")


def _monitor(pid: str) -> None:
    """After each watch window: if the recent history adds up to a sustained episode, open or extend an alert."""
    episode, _, _ = history.find_episode(store.history(pid))
    if episode is None:
        return
    alert, created = store.record_episode(pid, episode, history.ALERT_MERGE_S)
    tokens = store.guardian_push_tokens(pid) if created else []
    if tokens:  # in the background: a slow push service must not hold up the upload
        threading.Thread(target=notifier.new_alert, args=(alert, tokens), daemon=True).start()


# --- Sign-in (app/auth.py). Patients and linked guardians reach the /v2 patient routes; doctors use the clinic key.

def signed_in(request: Request, authorization: str | None = Header(None, max_length=512)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in first")
    account = store.session_account(authz.token_hash(authorization[7:].strip()))
    if account is None:
        raise HTTPException(status_code=401, detail="Your session has ended. Sign in again.")
    request.state.observability_account_id = account["id"]
    return account


def patient_or_guardian(pid: str, account: dict = Depends(signed_in)) -> dict:
    linked = store.guardian_patients(account["id"]) if account["role"] == "guardian" else []
    if not authz.may_access(account, pid, linked):
        raise HTTPException(status_code=403, detail="You don't have access to this patient")
    return account


def patient_self(pid: str, account: dict = Depends(signed_in)) -> dict:
    if account["role"] != "patient" or account["patient_id"] != pid:
        raise HTTPException(status_code=403, detail="Only the patient can do this")
    return account


def _account(a: dict) -> Account:
    if a["role"] == "guardian":
        patients = store.guardian_patients(a["id"])
    elif a["role"] == "doctor":
        patients = [s["patient_id"] for s in store.doctor_patients(a["id"])]
    else:
        patients = []
    return Account(id=a["id"], email=a["email"], role=a["role"], patient_id=a["patient_id"], patients=patients,
                   display_name=a.get("display_name"))


def _session(a: dict, request: Request) -> AuthSession:
    token, token_hash, expires = authz.new_session_token()
    store.add_session(token_hash, a["id"], expires)
    request.state.observability_account_id = a["id"]
    return AuthSession(token=token, expires_at=expires, account=_account(a))


@app.post("/v2/auth/register", response_model=AuthSession, status_code=201)
def register(r: RegisterRequest, request: Request):
    """Create a patient account (tied to the patient id the phone uploads with), a guardian or a doctor account.
    shortcut: a doctor account is not checked against a medical register; it sees nothing until a patient shares."""
    if r.patient_id and store.illustrative(r.patient_id):
        raise HTTPException(status_code=403, detail="the illustrative patient cannot have an account")
    a = store.add_account(r.email.strip().lower(), r.role, authz.hash_password(r.password), r.patient_id,
                          r.display_name.strip() if r.display_name else None)
    if a is None:
        raise HTTPException(status_code=409, detail="An account with this email or patient ID already exists")
    store.add_audit(r.patient_id or "-", f"account_created_{r.role}")
    return _session(a, request)


@app.post("/v2/auth/login", response_model=AuthSession)
def login(r: LoginRequest, request: Request):
    a = store.account_by_email(r.email.strip().lower())
    if a is None or not authz.check_password(r.password, a["password_hash"]):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return _session(a, request)


@app.post("/v2/auth/logout", status_code=204)
def logout(authorization: str = Header(max_length=512), _: dict = Depends(signed_in)):
    store.end_session(authz.token_hash(authorization[7:].strip()))


@app.get("/v2/auth/me", response_model=Account)
def me(account: dict = Depends(signed_in)):
    return _account(account)


@app.post("/v2/auth/me/push-tokens", status_code=204)
def add_push_token(t: PushTokenRequest, account: dict = Depends(signed_in)):
    """Register this phone for alert notifications (APNs device token or FCM registration token)."""
    store.add_push_token(account["id"], t.platform, t.token)


@app.delete("/v2/auth/me/push-tokens", status_code=204)
def remove_push_token(token: str = Query(min_length=10, max_length=4096), account: dict = Depends(signed_in)):
    store.remove_push_token(account["id"], token)


@app.post("/v2/patients/{pid}/guardian-invites", response_model=GuardianInvite, status_code=201)
def invite_guardian(pid: str, _: dict = Depends(patient_self)):
    """The patient creates a one-time code (24 h) and gives it to their guardian."""
    code, code_hash, expires = authz.new_invite_code()
    store.add_guardian_invite(code_hash, pid, expires)
    store.add_audit(pid, "guardian_invite_created")
    return GuardianInvite(code=code, expires_at=expires)


@app.get("/v2/patients/{pid}/guardians", response_model=list[GuardianInfo])
def list_guardians(pid: str, _: dict = Depends(patient_self)):
    return [GuardianInfo(id=g["id"], email=g["email"], linked_at=g["created_at"]) for g in store.patient_guardians(pid)]


@app.delete("/v2/patients/{pid}/guardians/{guardian_id}", status_code=204)
def remove_guardian(pid: str, guardian_id: str, _: dict = Depends(patient_self)):
    if not store.remove_guardian_link(guardian_id, pid):
        raise HTTPException(status_code=404, detail="not a guardian of this patient")
    store.add_audit(pid, "guardian_removed")


# --- Sharing with a doctor: the patient's consent, given as a one-time code, for a set number of days.

DOCTOR_CONSENT = ("I let the doctor who enters this code see my tremor history, daily summaries, alerts with my "
                  "guardians' answers, and who my guardians are{record}, for {days} days. Kineon does not diagnose. "
                  "I can stop sharing at any time in my account.")


@app.post("/v2/patients/{pid}/doctor-invites", response_model=DoctorInvite, status_code=201)
def invite_doctor(pid: str, r: DoctorInviteRequest, _: dict = Depends(patient_self)):
    """The patient creates a one-time code (24 h) and gives it to their doctor; access lasts access_days from linking."""
    code, code_hash, expires = authz.new_invite_code()
    store.add_doctor_invite(code_hash, pid, expires, r.access_days, r.share_record)
    store.add_audit(pid, f"doctor_invite_created:{r.access_days}d{':record' if r.share_record else ''}")
    return DoctorInvite(code=code, expires_at=expires, access_days=r.access_days, share_record=r.share_record,
                        consent=DOCTOR_CONSENT.format(record=", and my medical record" if r.share_record else "",
                                                      days=r.access_days))


def _doctor_share(s: dict) -> DoctorShare:
    return DoctorShare(doctor_id=s["doctor_id"], email=s["email"], display_name=s["display_name"],
                       granted_at=s["granted_at"], expires_at=s["expires_at"], share_record=bool(s["share_record"]))


@app.get("/v2/patients/{pid}/doctors", response_model=list[DoctorShare])
def list_doctors(pid: str, _: dict = Depends(patient_or_guardian)):
    """Doctors who can see this patient's data now. Guardians see it too: their alert answers go to these doctors."""
    return [_doctor_share(s) for s in store.patient_doctors(pid)]


@app.delete("/v2/patients/{pid}/doctors/{doctor_id}", status_code=204)
def stop_sharing(pid: str, doctor_id: str, _: dict = Depends(patient_self)):
    if not store.revoke_doctor_share(doctor_id, pid):
        raise HTTPException(status_code=404, detail="not a doctor this patient shares with")
    store.add_audit(pid, f"doctor_share_revoked:{doctor_id}")


def doctor_account(account: dict = Depends(signed_in)) -> dict:
    if account["role"] != "doctor":
        raise HTTPException(status_code=403, detail="Only a doctor account can do this")
    return account


def _doctor_patient(share: dict) -> DoctorPatient:
    pid = share["patient_id"]
    points = store.history(pid)
    alerts = store.alerts(pid)
    episode = history.find_episode(points)[0] if points else None
    today = daily.summarise(points, alerts, days=1)[0] if points else None
    return DoctorPatient(patient_id=pid, granted_at=share["granted_at"], expires_at=share["expires_at"],
                         share_record=bool(share["share_record"]), guardians=len(store.patient_guardians(pid)),
                         open_alerts=sum(a.status == "open" for a in alerts),
                         concern=episode is not None or (bool(points) and history.find_concern(points) is not None),
                         sustained=episode is not None, last_reading_at=max((p.at for p in points), default=None),
                         tremor_minutes_today=today.tremor_minutes if today else None)


@app.post("/v2/doctor/links", response_model=DoctorPatient)
def link_doctor(r: DoctorLinkRequest, account: dict = Depends(doctor_account)):
    """A doctor enters the code the patient gave them."""
    pid = store.use_doctor_invite(authz.token_hash(authz.normalise_code(r.code)), account["id"])
    if pid is None:
        raise HTTPException(status_code=400, detail="That code is wrong, already used, or older than 24 hours")
    store.add_audit(pid, f"doctor_linked:{account['id']}")
    return _doctor_patient(store.doctor_share(account["id"], pid))


@app.get("/v2/doctor/patients", response_model=list[DoctorPatient])
def doctor_patients(account: dict = Depends(doctor_account)):
    """The doctor's patients: everyone whose share is in force, newest first."""
    return [_doctor_patient(s) for s in store.doctor_patients(account["id"])]


@app.post("/v2/guardian/links", response_model=Account)
def link_patient(r: GuardianLinkRequest, account: dict = Depends(signed_in)):
    """A guardian enters the patient's invite code."""
    if account["role"] != "guardian":
        raise HTTPException(status_code=403, detail="Only a guardian account can be linked to a patient")
    pid = store.use_guardian_invite(authz.token_hash(authz.normalise_code(r.code)), account["id"])
    if pid is None:
        raise HTTPException(status_code=400, detail="That code is wrong, already used, or older than 24 hours")
    store.add_audit(pid, "guardian_linked")
    return _account(account)


def _score(w: MotionWindow):
    # The model was trained on watch windows only, so phone readings stay with the rules.
    rules = r = score_window(w.accel, w.sample_rate_hz)
    p = None
    if gate is not None and w.source == "watch":
        if not (rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS):
            try:
                p = gate.probability(w.accel, w.sample_rate_hz, w.gyro)
            except Exception:  # apply() below falls back to the rules and logs it
                p = None
        r = gate.apply(w.accel, w.sample_rate_hz, r, gyro=w.gyro)
    if r.status == "ok" and w.source == "watch":
        r = _personal(w, r)
    _note_decision(w, rules, r, p)
    return r


def _note_decision(w: MotionWindow, rules: ScoreResult, final: ScoreResult, p: float | None) -> None:
    if rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS:
        decision = "quality"
    elif p is None:
        decision = "rules_only"
    elif p >= gate.tremor_at_or_above:
        decision = "tremor"
    elif p <= gate.not_tremor_at_or_below:
        decision = "not_tremor"
    else:
        decision = "not_sure"
    state = capture.state(w.patient_id) if capture.enabled else None
    d = ModelDecision(patient_id=w.patient_id, started_at=w.started_at, source=w.source, decision=decision,
                      probability=None if p is None else round(float(p), 4),
                      model_version=gate.version if gate is not None and w.source == "watch" else None,
                      rules_status=rules.status, rules_reason=rules.reason, rules_score=rules.tremor_score,
                      final_status=final.status, final_reason=final.reason, final_score=final.tremor_score,
                      label=state.label if state else None)
    with _recent_lock:
        _recent[w.patient_id].append(d)


def _personal(w: MotionWindow, r):
    """A tremor-like window that matches the person's own recorded everyday movement is withheld, not scored."""
    calibration = store.calibrations(w.patient_id)
    if not calibration:
        return r
    found = personal.match(extract(w.accel, w.sample_rate_hz, w.gyro), calibration)
    if found is None:
        return r
    return ScoreResult(status="insufficient_data", reason="voluntary_movement",
                       activity=personal.ACTIVITY_NAMES.get(found[0], "unknown"))


def _calibration_status(pid: str) -> CalibrationStatus:
    counts = {a: len(v) for a, v in store.calibrations(pid).items()}
    return CalibrationStatus(patient_id=pid, windows=counts,
                             ready=sorted(a for a, n in counts.items() if n >= personal.MIN_WINDOWS))


@app.post("/v2/patients/{pid}/calibration", response_model=CalibrationStatus)
def add_calibration(pid: str, c: CalibrationWindow, _: dict = Depends(patient_or_guardian)):
    """Record one window of the patient's own everyday movement, done under normal conditions while observed."""
    if store.illustrative(pid):
        raise HTTPException(status_code=403, detail="the illustrative patient cannot be calibrated")
    r = score_window(c.window.accel, c.window.sample_rate_hz)
    if r.status == "insufficient_data" and r.reason in QUALITY_REASONS:
        raise HTTPException(status_code=422, detail=f"window not usable for calibration: {r.reason}")
    f = extract(c.window.accel, c.window.sample_rate_hz, c.window.gyro)
    store.add_calibration(pid, c.activity, [f[k] for k in FEATURE_NAMES])
    return _calibration_status(pid)


@app.get("/v2/patients/{pid}/calibration", response_model=CalibrationStatus)
def get_calibration(pid: str, _: dict = Depends(patient_or_guardian)):
    return _calibration_status(pid)


@app.delete("/v2/patients/{pid}/calibration", response_model=CalibrationStatus)
def clear_calibration(pid: str, _: dict = Depends(patient_or_guardian)):
    store.clear_calibrations(pid)
    return _calibration_status(pid)


@app.get("/v2/patients/{pid}/status", response_model=MonitorStatus)
def monitor_status(pid: str, _: dict = Depends(patient_or_guardian)):
    """Concern (about a minute of tremor-like windows) and sustained episode (a long, steady run, which opens an
    alert), judged on the recent history against the person's own baseline."""
    points = store.history(pid)
    episode, bar, base = history.find_episode(points)
    concern = history.find_concern(points)
    return MonitorStatus(patient_id=pid, sustained=episode is not None, episode=episode, threshold=round(bar, 1),
                         concern=concern is not None or episode is not None,
                         concern_since=concern.since if concern else (episode.started_at if episode else None),
                         baseline_score=base, calibrated_activities=_calibration_status(pid).ready,
                         open_alerts=sum(a.status == "open" for a in store.alerts(pid)))


# --- Clinical replay (app/clinical.py): a real patient's recording played through the watch path. Off unless
# KINEON_CLINICAL_REPLAY=1; for a demo patient on a demo server.

def _replay_window(w: MotionWindow) -> None:
    """The /v1/windows path for a watch window, without capture: replayed data must never become training data."""
    store.add_score(w.patient_id, w.started_at, _score(w), raw=w)
    _monitor(w.patient_id)


def _replay_on() -> None:
    if not clinical.enabled():
        raise HTTPException(status_code=403, detail="Clinical replay is off. Start the backend with "
                                                    "KINEON_CLINICAL_REPLAY=1 to use it.")


@app.get("/v2/clinical-cases", response_model=list[ClinicalCase])
def clinical_cases(_: dict = Depends(signed_in)):
    """Real patients' recordings available for replay (empty when replay is off or no cases are installed)."""
    return clinical.cases() if clinical.enabled() else []


@app.post("/v2/patients/{pid}/clinical-replay", response_model=ClinicalReplay, status_code=201)
def start_clinical_replay(pid: str, r: ClinicalReplayRequest, _: dict = Depends(patient_or_guardian)):
    """Play a case into this patient's history, one window every seconds_between, as if the watch sent it."""
    _replay_on()
    if store.illustrative(pid):
        raise HTTPException(status_code=403, detail="the illustrative patient cannot receive readings")
    case = clinical.load(r.case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="unknown clinical case")
    replay = clinical.start(pid, case, r.seconds_between, _replay_window)
    if replay is None:
        raise HTTPException(status_code=409, detail="a replay is already running for this patient")
    store.add_audit(pid, f"clinical_replay:{case['id']}")
    return replay.status()


@app.get("/v2/patients/{pid}/clinical-replay", response_model=ClinicalReplay)
def clinical_replay_status(pid: str, _: dict = Depends(patient_or_guardian)):
    replay = clinical.get(pid)
    if replay is None:
        raise HTTPException(status_code=404, detail="no clinical replay for this patient")
    return replay.status()


@app.delete("/v2/patients/{pid}/clinical-replay", response_model=ClinicalReplay)
def stop_clinical_replay(pid: str, _: dict = Depends(patient_or_guardian)):
    replay = clinical.get(pid)
    if replay is None:
        raise HTTPException(status_code=404, detail="no clinical replay for this patient")
    replay.stop()
    replay.join(2)
    return replay.status()


def _daily(pid: str, days: int, tz_offset_minutes: int) -> DailySummary:
    return DailySummary(patient_id=pid, tz_offset_minutes=tz_offset_minutes, illustrative=store.illustrative(pid),
                        days=daily.summarise(store.history(pid), store.alerts(pid), days, tz_offset_minutes))


@app.get("/v2/patients/{pid}/daily", response_model=DailySummary)
def patient_daily(pid: str, days: int = Query(14, ge=1, le=90), tz_offset_minutes: int = Query(0, ge=-840, le=840),
                  _: dict = Depends(patient_or_guardian)):
    """Per day: time worn, minutes of tremor, its rhythm, worst hour and bouts. Watch readings only."""
    return _daily(pid, days, tz_offset_minutes)


@app.get("/v2/patients/{pid}/alerts", response_model=list[Alert])
def patient_alerts(pid: str, _: dict = Depends(patient_or_guardian)):
    """Alerts for the patient's guardian (or the patient) to confirm or mark as a false positive."""
    return store.alerts(pid)


# --- Guardian live view and emergencies (docs/guardian-app.md). The guardian app polls one route; the patient's
# phone shares its location and can call an emergency a false alarm.

def _decision_for(pid: str, at: datetime) -> ModelDecision | None:
    with _recent_lock:
        items = list(_recent.get(pid, ()))
    return next((d for d in reversed(items) if abs((d.started_at - at).total_seconds()) < 1), None)


def _shown_emergency(pid: str) -> Emergency | None:
    """The open emergency with the patient's location, else the latest one resolved in the last 30 minutes."""
    emergencies = store.emergencies(pid, 5)
    opened = next((e for e in emergencies if e.state == "open"), None)
    if opened:
        loc = store.location(pid)
        fresh = loc and loc.at > datetime.now(UTC) - timedelta(seconds=LOCATION_MAX_AGE_S)
        return opened.model_copy(update={"location": loc if fresh else None})
    recent = datetime.now(UTC) - timedelta(seconds=EMERGENCY_RECENT_S)
    return next((e for e in emergencies if e.resolved_at and e.resolved_at > recent), None)


@app.get("/v2/patients/{pid}/live", response_model=GuardianLive)
def guardian_live(pid: str, _: dict = Depends(patient_or_guardian)):
    """The guardian app's one poll: newest watch reading, the model's answer, quiet / watching / emergency."""
    _end_quiet_emergencies(pid)
    real = store.history(pid, since=datetime.now(UTC) - timedelta(days=1))
    with _simulated_lock:
        simulated = list(_simulated.get(pid, ()))
    newest_real = real[-1] if real else None
    newest_sim = simulated[-1] if simulated else None
    use_sim = newest_sim is not None and (newest_real is None or newest_sim.at > newest_real.at)
    reading = newest_sim if use_sim else newest_real
    decision = _decision_for(SIMULATED_PREFIX + pid if use_sim else pid, reading.at) if reading else None
    emergency = _shown_emergency(pid)
    watching = False
    for points in (real, simulated):
        if points:
            now = max(p.at for p in points)
            bar = history.concern_bar(points, now)
            fresh = now > datetime.now(UTC) - timedelta(seconds=history.CONCERN_LOOKBACK_S)
            watching |= fresh and any(history.tremor_like(p, bar) for p in points
                                      if p.at >= now - timedelta(seconds=history.CONCERN_LOOKBACK_S))
    state = "emergency" if emergency and emergency.state == "open" else "watching" if watching else "quiet"
    return GuardianLive(patient_id=pid, state=state, reading=reading, reading_simulated=use_sim, decision=decision,
                        emergency=emergency, watch_seen_at=newest_real.at if newest_real else None)


@app.get("/v2/patients/{pid}/readings", response_model=list[TimelinePoint])
def recent_readings(pid: str, hours: float = Query(6, gt=0, le=24), _: dict = Depends(patient_or_guardian)):
    """The patient's watch windows of the last hours, oldest first, for the guardian's chart. Never simulated ones."""
    return store.history(pid, since=datetime.now(UTC) - timedelta(hours=hours))


@app.post("/v2/patients/{pid}/location", status_code=204)
def share_location(pid: str, loc: PatientLocation, _: dict = Depends(patient_self)):
    """The patient's phone, while they share it. Guardians see it only during an open emergency."""
    store.set_location(pid, loc)


@app.get("/v2/patients/{pid}/emergencies", response_model=list[Emergency])
def patient_emergencies(pid: str, _: dict = Depends(patient_or_guardian)):
    _end_quiet_emergencies(pid)
    return store.emergencies(pid)


def _open_emergency(eid: str) -> Emergency:
    e = store.emergency(eid)
    if e is None:
        raise HTTPException(status_code=404, detail="No such emergency")
    if e.state != "open":
        raise HTTPException(status_code=409, detail="This emergency is already closed")
    return e


@app.post("/v2/emergencies/{eid}/false-alarm", response_model=Emergency)
def emergency_false_alarm(eid: str, body: FalseAlarm, account: dict = Depends(signed_in)):
    """The patient says it was not tremor; their guardians see "All clear" straight away."""
    e = _open_emergency(eid)
    if account["role"] != "patient" or account["patient_id"] != e.patient_id:
        raise HTTPException(status_code=403, detail="Only the patient can call this a false alarm")
    store.add_audit(e.patient_id, "emergency_false_alarm")
    return store.resolve_emergency(eid, "false_alarm", "patient", reason=body.reason)


@app.post("/v2/emergencies/{eid}/answer", response_model=Emergency)
def emergency_answer(eid: str, body: EmergencyAnswer, account: dict = Depends(signed_in)):
    """A guardian's answer after checking on the patient."""
    e = _open_emergency(eid)
    patient_or_guardian(e.patient_id, account)
    store.add_audit(e.patient_id, f"emergency_{body.verdict}")
    return store.resolve_emergency(eid, body.verdict, "guardian" if account["role"] == "guardian" else "patient",
                                   note=body.note)


def _configured_guardian_phone_device(pid: str, account: dict) -> str:
    device_hash = os.environ.get("KINEON_LIVE_PHONE_DEVICE_HASH")
    if (
        not device_hash
        or pid != os.environ.get("KINEON_LIVE_PHONE_PATIENT_ID")
        or account["role"] != "guardian"
        or account["id"] != os.environ.get("KINEON_LIVE_PHONE_GUARDIAN_ID")
    ):
        raise HTTPException(status_code=403, detail="Live phone sharing is disabled for this pairing")
    return device_hash


def live_phone_device(pid: str, account: dict = Depends(patient_or_guardian)) -> str:
    return _configured_guardian_phone_device(pid, account)


@app.get("/v2/patients/{pid}/live-phone-reading", response_model=LivePhoneReading | None)
def live_phone_reading(pid: str, response: Response, device_hash: str = Depends(live_phone_device)):
    """Latest scored phone window for the explicitly enabled local demo pairing."""
    response.headers["Cache-Control"] = "no-store"
    return store.latest_live_phone_reading(pid, device_hash)


@app.get("/v2/patients/{pid}/live-phone-trends", response_model=list[LivePhoneDay])
def live_phone_trends(
    pid: str, response: Response, months: bool = False, device_hash: str = Depends(live_phone_device),
):
    """Daily phone score summaries for the authorized pairing."""
    today = datetime.now(UTC).date()
    start = _four_month_start(today) if months else today - timedelta(days=today.weekday() + 21)
    response.headers["Cache-Control"] = "no-store"
    return store.live_phone_days(pid, device_hash, start, today + timedelta(days=1))


def _four_month_start(today: date) -> date:
    month = today.replace(day=1)
    for _ in range(3):
        month = (month - timedelta(days=1)).replace(day=1)
    return month


@app.get("/v2/patients/{pid}/illustrative-live-phone-trends", response_model=list[LivePhoneDay])
def illustrative_live_phone_trends(pid: str, response: Response, account: dict = Depends(patient_or_guardian)):
    """Generate synthetic daily trends for preview without storing or reading patient scores."""
    if pid != os.environ.get("KINEON_LIVE_PHONE_PATIENT_ID"):
        raise HTTPException(status_code=404, detail="Illustrative history is unavailable")
    if account["role"] == "guardian":
        _configured_guardian_phone_device(pid, account)
    today = datetime.now(UTC).date()
    start = _four_month_start(today)
    response.headers["Cache-Control"] = "no-store"
    days = []
    for offset in range((today - start).days + 1):
        day = start + timedelta(days=offset)
        ordinal = day.toordinal()
        average = round(27 + 8 * sin(ordinal / 4) + 9 * sin(ordinal / 14) + 4 * sin(ordinal * 1.7), 1)
        scored = 8 + ordinal % 6
        days.append(LivePhoneDay(
            day=day, windows=scored + ordinal % 3, scored_windows=scored,
            average_score=average, min_score=round(average - 5, 1), max_score=round(average + 9, 1),
        ))
    return days


@app.post("/v2/alerts/{alert_id}/verdict", response_model=Alert)
def alert_verdict(alert_id: str, v: AlertVerdict, account: dict = Depends(signed_in)):
    """Guardian or patient answers an alert: real tremor, false positive (with its cause), or unsure, plus notes."""
    existing = store.alert(alert_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="unknown alert")
    patient_or_guardian(existing.patient_id, account)
    a = store.resolve_alert(alert_id, v.model_copy(update={"reported_by": account["role"]}))
    store.add_audit(a.patient_id, f"alert_{v.verdict}")
    return a


@app.post("/v2/patients/{pid}/exam", response_model=ExamProfile)
def tremor_exam(pid: str, req: ExamRequest, _: dict = Depends(patient_or_guardian)):
    """Guided exam: rest, posture, kinetic, loaded and tapping tasks measured with the watch. Observations, not a diagnosis."""
    if not any(req.windows.values()):
        raise HTTPException(status_code=422, detail="send windows for at least one exam task")
    return exam.profile(pid, req.windows, req.tapping_hz)


@app.get("/v2/model/recent", response_model=list[ModelDecision])
def recent_model_decisions(patient_id: str = Query(min_length=1, max_length=80), limit: int = Query(20, ge=1, le=RECENT_DECISIONS)):
    """The latest windows' decisions for one patient id, newest first: model answer, probability, rules, label.
    In memory only (cleared on restart), for checking a model live; the patient's history is the timeline."""
    with _recent_lock:
        items = list(_recent.get(patient_id, ()))
    return sorted(items, key=lambda d: d.started_at, reverse=True)[:limit]


@app.get("/v2/model", response_model=ModelInfo)
def model_info():
    if gate is None:
        return ModelInfo(active=False, error=gate_error)
    return ModelInfo(active=True, model_version=gate.version, kind=gate.kind,
                     feature_version=gate.meta.get("feature_version"),
                     not_tremor_at_or_below=gate.not_tremor_at_or_below,
                     tremor_at_or_above=gate.tremor_at_or_above, synthetic_data=gate.synthetic)


@app.post("/v1/phone-test", response_model=ScoreResult)
def post_phone_test(w: MotionWindow):
    r = score_window(w.accel, w.sample_rate_hz)
    store.add_score(w.patient_id, w.started_at, r, raw=w)
    capture.record(w, route="phone-test")
    return r


def _capture_on() -> None:
    if not capture.enabled:
        raise HTTPException(status_code=404, detail="capture mode is off (set KINEON_CAPTURE_DIR)")


@app.post("/v2/capture/label", response_model=CaptureState)
def set_capture_label(c: CaptureLabel):
    """Label the windows this patient id sends from now on. Capture mode only; for collecting training data."""
    _capture_on()
    return capture.set_label(c)


@app.get("/v2/capture/label", response_model=CaptureState)
def get_capture_label(patient_id: str = Query(min_length=1, max_length=80)):
    _capture_on()
    state = capture.state(patient_id)
    if state is None:
        raise HTTPException(status_code=404, detail="no label set for this patient id")
    return state


@app.get("/v1/patients/{pid}/timeline", response_model=Timeline)
def get_timeline(pid: str, x_patient_device_key: str | None = Header(None, min_length=32, max_length=128)):
    _known(pid)
    return _timeline(pid, device_key=x_patient_device_key)


@app.post("/v1/patients/{pid}/doses", status_code=201)
def post_dose(pid: str, d: DoseEvent):
    store.add_dose(pid, d)


@app.get("/v1/patients/{pid}/baseline", response_model=Baseline)
def get_baseline(pid: str, x_patient_device_key: str | None = Header(None, min_length=32, max_length=128)):
    _known(pid)
    return compute_baseline(pid, store.points(pid, device_hash=_h(x_patient_device_key) if x_patient_device_key else None))


@app.get("/v1/review-queue", response_model=list[ReviewItem])
def get_review_queue():
    return store.uncertain()


@app.post("/v1/review-queue/{item_id}")
def post_verdict(item_id: str, v: ReviewVerdict):
    if not (item_id.isdigit() and store.add_review(int(item_id), v)):
        raise HTTPException(status_code=404, detail="unknown review item")


@app.post("/v1/patients/{pid}/report", response_model=Report)
def post_report(pid: str, lang: Lang = "en"):
    return _report(pid, lang)


def _report(pid: str, lang: Lang, *, archived: bool = False) -> Report:
    if not archived:
        _known(pid)
    tl = _timeline(pid, archived=archived)
    return Report(patient_id=pid, summary=summary_text(compute(tl), lang), disclaimer=DISCLAIMER[lang], lang=lang)


@app.post("/v1/patients/{pid}/export", response_class=Response)
def post_export(pid: str, body: ExportRequest, format: str = Query(pattern="^(pdf|csv|png)$")):
    return _export(pid, format, body.consent_id)


def _export(pid: str, format: str, consent_id: str | None, *, archived: bool = False) -> Response:
    _known(pid)
    if not archived and (not consent_id or not store.consent_active(pid, consent_id)):
        store.add_audit(pid, "export_denied", consent_id, format)
        raise HTTPException(status_code=403, detail="no active patient consent for export")
    tl = _timeline(pid, archived=archived)
    data, media = {
        "pdf": (pdf_bytes, "application/pdf"),
        "csv": (csv_bytes, "text/csv"),
        "png": (chart_png, "image/png"),
    }[format]
    return _signed_file(pid, data(tl), media, format, f"tremortrack-report.{format}", consent_id)


def _signed_file(pid: str, body: bytes, media: str, fmt: str, filename: str, consent_id: str | None = None,
                 action: str = "export") -> Response:
    """Sign a file's SHA-256 (checkable at /v1/verify/{digest}) and send it with the digest in X-Report-Digest."""
    digest = hashlib.sha256(body).hexdigest()
    store.add_export(digest, pid, fmt, datetime.now(UTC), signer.sign(digest))
    store.add_audit(pid, action, consent_id, fmt, digest)
    return Response(body, media_type=media,
                    headers={"X-Report-Digest": digest, "Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/v1/verify/{digest}", response_model=VerifyResult)
def get_verify(digest: str):
    row = store.get_export(digest)
    if row and signer.verify(digest, row["signature"]):
        return VerifyResult(valid=True, signed_at=datetime.fromisoformat(row["signed_at"]))
    return VerifyResult(valid=False)


@app.post("/v1/patients/{pid}/calm/evaluate", response_model=CalmDecision)
def post_calm_evaluate(pid: str, r: CalmEvaluateRequest):
    _known(pid)
    d = decide(r, store.episodes_since(pid, datetime.now(UTC) - timedelta(hours=24)))
    if d.trigger:
        d.episode_id = store.add_episode(pid, r.manual)
    return d


@app.post("/v1/patients/{pid}/calm/outcome", status_code=201)
def post_calm_outcome(pid: str, o: CalmOutcome):
    _known(pid)
    if not store.set_outcome(pid, o):
        raise HTTPException(status_code=404, detail="unknown episode")


@app.get("/v1/calm/script", response_class=Response)
def get_calm_script(lang: Lang = "en"):
    try:
        audio = synthesize(lang)
    except VoiceUnavailable:
        raise HTTPException(status_code=503, detail="calm voice is not configured")
    except VoiceFailed:
        raise HTTPException(status_code=502, detail="voice provider error")
    return Response(audio, media_type="audio/mpeg")


@app.post("/v1/patients/{pid}/consent", response_model=Consent, status_code=201)
def post_consent(pid: str):
    _known(pid)
    return Consent(consent_id=store.add_consent(pid))


@app.delete("/v1/patients/{pid}/consent/{cid}")
def delete_consent(pid: str, cid: str):
    if not store.revoke_consent(pid, cid):
        raise HTTPException(status_code=404, detail="unknown or already withdrawn consent")


# ---- Clinic file access and separately approved live sharing.
CODE_MINUTES = 10      # how long a request waits for the patient
ACTIVE_HOURS = 24      # how long an approved link works before the doctor must ask again
MAX_CODE_TRIES = 5     # wrong codes allowed per request, then it locks


def _h(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def clinic_access(x_clinic_key: str | None = Header(None, max_length=256)) -> None:
    expected = os.environ.get("KINEON_CLINIC_KEY")
    if not expected or not x_clinic_key or not _same(_h(expected), _h(x_clinic_key)):
        raise HTTPException(status_code=401, detail="Enter your clinic access key")


@app.get(METRICS_PATH, response_model=ObservabilitySnapshot)
def observability_snapshot(response: Response, x_observability_key: str | None = Header(None, max_length=256)):
    """Read aggregate API metrics using the observability access key."""
    expected = os.environ.get("KINEON_OBSERVABILITY_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="Observability access has not been configured")
    if not x_observability_key or not _same(_h(expected), _h(x_observability_key)):
        raise HTTPException(status_code=401, detail="Invalid observability access key")
    response.headers["Cache-Control"] = "no-store"
    return app.state.request_metrics.snapshot()


def patient_file_access(pid: str, x_clinic_key: str | None = Header(None, max_length=256)) -> None:
    if not store.illustrative(pid):
        clinic_access(x_clinic_key)


def doctor_file_access(pid: str, request: Request, x_clinic_key: str | None = Header(None, max_length=256),
                       authorization: str | None = Header(None, max_length=512)) -> dict | None:
    """The clinic key (as before), or a signed-in doctor the patient shares with now. Returns the share, or None
    for the clinic key."""
    if not (authorization and authorization.lower().startswith("bearer ")):
        patient_file_access(pid, x_clinic_key)
        return None
    account = doctor_account(signed_in(request, authorization))
    share = store.doctor_share(account["id"], pid)
    if share is None:
        raise HTTPException(status_code=403, detail="This patient is not sharing with you, or the share has ended")
    return share


def _state(link: dict) -> str:
    live = link["state"] in ("pending", "patient_approved", "active")
    return "expired" if live and datetime.fromisoformat(link["expires_at"]) <= datetime.now(UTC) else link["state"]


def _doctor_owns(link_id: str, claim_secret: str | None) -> dict:
    link = store.link(link_id)
    # 404 whether the link is missing or the secret is wrong, so an unknown id reveals nothing
    if not link or not claim_secret or not _same(_h(claim_secret), link["claim_hash"]):
        raise HTTPException(status_code=404, detail="unknown link")
    return link


@app.post("/v1/links", response_model=LinkCreated, status_code=201)
def post_link(r: LinkRequest, _: None = Depends(clinic_access)):
    if store.illustrative(r.patient_id):
        raise HTTPException(status_code=403, detail="the illustrative patient has no live feed")
    code, claim = f"{secrets.randbelow(10**6):06d}", secrets.token_urlsafe(24)
    expires = datetime.now(UTC) + timedelta(minutes=CODE_MINUTES)
    lid = store.create_link(r.patient_id, r.doctor_name.strip(), _h(code), _h(claim), expires)
    store.add_audit(r.patient_id, "link_requested")
    return LinkCreated(link_id=lid, code=code, claim_secret=claim, expires_at=expires)


@app.get("/v1/links/{link_id}", response_model=LinkStatus)
def get_link(link_id: str, x_claim_secret: str | None = Header(None)):
    link = _doctor_owns(link_id, x_claim_secret)
    return LinkStatus(link_id=link_id, patient_id=link["patient_id"], doctor_name=link["doctor_name"],
                      state=_state(link), expires_at=datetime.fromisoformat(link["expires_at"]))


@app.post("/v1/links/approve", response_model=LinkApproved)
def post_link_approve(a: LinkApprove, x_patient_device_key: str | None = Header(None, min_length=32, max_length=128)):
    link = store.pending_link(a.patient_id)
    if not link or _state(link) != "pending":
        raise HTTPException(status_code=404, detail="no pending request for this patient")
    if link["attempts"] >= MAX_CODE_TRIES:
        store.set_link(link["id"], state="locked")
        raise HTTPException(status_code=403, detail="too many wrong codes, ask the doctor for a new one")
    secret = secrets.token_urlsafe(24) if _same(_h(a.code), link["code_hash"]) else None
    record = a.record.model_dump_json() if secret and a.record else None
    if not store.record_link_attempt(link["id"], link["attempts"], _h(secret) if secret else None, record,
                                     _h(x_patient_device_key) if x_patient_device_key else None):
        raise HTTPException(status_code=409, detail="request changed, try again")
    if secret is None:
        raise HTTPException(status_code=403, detail="wrong code")
    store.add_audit(a.patient_id, "link_approved")
    return LinkApproved(link_id=link["id"], patient_secret=secret)


@app.post("/v1/links/{link_id}/confirm", response_model=LinkToken)
def post_link_confirm(link_id: str, x_claim_secret: str | None = Header(None)):
    link = _doctor_owns(link_id, x_claim_secret)
    if _state(link) != "patient_approved":
        raise HTTPException(status_code=409, detail="the patient has not approved this request")
    token, expires = secrets.token_urlsafe(32), datetime.now(UTC) + timedelta(hours=ACTIVE_HOURS)
    consent = store.confirm_link(link_id, link["patient_id"], _h(token), expires)
    if consent is None:
        raise HTTPException(status_code=409, detail="the patient approval is no longer available")
    store.add_audit(link["patient_id"], "link_active", consent)
    return LinkToken(token=token, expires_at=expires)


@app.delete("/v1/links/{link_id}")
def delete_link(link_id: str, x_claim_secret: str | None = Header(None), x_patient_secret: str | None = Header(None)):
    link = store.link(link_id)
    by_doctor = link and x_claim_secret and _same(_h(x_claim_secret), link["claim_hash"])
    by_patient = link and x_patient_secret and link["patient_hash"] and _same(_h(x_patient_secret), link["patient_hash"])
    if not (by_doctor or by_patient):
        raise HTTPException(status_code=404, detail="unknown link")
    consent = store.revoke_link(link_id)
    store.add_audit(link["patient_id"], "link_revoked", consent)


@app.put("/v1/links/{link_id}/record")
def put_link_record(link_id: str, record: MedicalRecord, x_patient_secret: str | None = Header(None)):
    link = store.link(link_id)
    ok = link and x_patient_secret and link["patient_hash"] and _same(_h(x_patient_secret), link["patient_hash"])
    if not ok or _state(link) not in ("patient_approved", "active"):
        raise HTTPException(status_code=404, detail="unknown link")
    if not store.set_link_record(link_id, record.model_dump_json()):
        raise HTTPException(status_code=404, detail="unknown link")


@app.get("/v1/doctor/patients/{pid}/live", response_model=TimelinePoint | None)
def doctor_live(pid: str, authorization: str | None = Header(None), _: None = Depends(clinic_access)):
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    link = store.active_link(pid, _h(token)) if token else None
    if not link:
        raise HTTPException(status_code=403, detail="Live sharing needs an active patient approval")
    return store.live_point(pid, _h(token))


@app.get("/v1/doctor/patients/{pid}/timeline", response_model=Timeline)
def doctor_timeline(pid: str, _: None = Depends(patient_file_access)):
    return _timeline(pid, archived=True)


@app.get("/v1/doctor/patients/{pid}/baseline", response_model=Baseline)
def doctor_baseline(pid: str, _: None = Depends(patient_file_access)):
    return compute_baseline(pid, store.points(pid, archived=True))


@app.get("/v1/doctor/patients/{pid}/record", response_model=MedicalRecord)
def doctor_record(pid: str, _: None = Depends(patient_file_access)):
    body = store.record(pid)
    if body is None:
        raise HTTPException(status_code=404, detail="no medical record is saved for this patient")
    return MedicalRecord.model_validate_json(body)


@app.post("/v1/doctor/patients/{pid}/report", response_model=Report)
def doctor_report(pid: str, lang: Lang = "en", _: None = Depends(patient_file_access)):
    return _report(pid, lang, archived=True)


@app.post("/v1/doctor/patients/{pid}/export", response_class=Response)
def doctor_export(pid: str, format: str = Query(pattern="^(pdf|csv|png)$"), _: None = Depends(patient_file_access)):
    return _export(pid, format, None, archived=True)


@app.get("/v1/doctor/patients/{pid}/review-queue", response_model=list[ReviewItem])
def doctor_review_queue(pid: str, _: None = Depends(patient_file_access)):
    return store.uncertain(pid=pid, archived=True)


@app.post("/v1/doctor/patients/{pid}/review-queue/{item_id}")
def doctor_verdict(pid: str, item_id: str, v: ReviewVerdict, _: None = Depends(patient_file_access)):
    if not (item_id.isdigit() and store.add_review(int(item_id), v, pid=pid)):
        raise HTTPException(status_code=404, detail="unknown review item")


@app.get("/v2/doctor/patients/{pid}/daily", response_model=DailySummary)
def doctor_daily(pid: str, days: int = Query(14, ge=1, le=90), tz_offset_minutes: int = Query(0, ge=-840, le=840),
                 _: dict | None = Depends(doctor_file_access)):
    """The same daily summary for the doctor's dashboard (clinic key or a doctor the patient shares with)."""
    _known(pid)
    return _daily(pid, days, tz_offset_minutes)


@app.get("/v2/doctor/patients/{pid}/alerts", response_model=list[Alert])
def doctor_alerts(pid: str, _: dict | None = Depends(doctor_file_access)):
    """The alert log with guardian verdicts and notes, for the doctor's dashboard."""
    _known(pid)
    return store.alerts(pid)


# The patient file for a doctor the patient shares with (or the clinic key): v2 twins of the /v1/doctor file routes.

# --- The clinic dashboard (dashboard /clinic): every reading, its raw signal, and emergencies.

@app.get("/v2/doctor/patients/{pid}/readings", response_model=list[DoctorReading])
def doctor_readings(pid: str, since: datetime | None = None, limit: int = Query(5000, ge=1, le=20000),
                    _: dict | None = Depends(doctor_file_access)):
    """Readings after `since` (all if omitted), at most `limit` of the newest, oldest first. Poll with the last `at`."""
    return store.readings(pid, since, limit)


@app.get("/v2/doctor/patients/{pid}/readings/{reading_id}/raw", response_model=RawWindow)
def doctor_raw_window(pid: str, reading_id: int, _: dict | None = Depends(doctor_file_access)):
    """One reading's raw signal, its spectrum, and what the deployed model makes of it now."""
    w = store.raw_window(pid, reading_id)
    if w is None:
        raise HTTPException(status_code=404, detail="No raw signal was kept for this reading")
    a = np.asarray(w["accel"], dtype=float)
    spectrum: list[tuple[float, float]] = []
    if len(a) >= 16:
        f, p = feature_spectrum(detrend(a, axis=0), w["sample_rate_hz"])
        spectrum = [(round(float(hz), 3), float(pw)) for hz, pw in zip(f, p) if hz <= 25]
    prob = decision = None
    if gate is not None and w["source"] == "watch":
        rules = score_window(w["accel"], w["sample_rate_hz"])
        if rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS:
            decision = "quality"
        else:
            prob = gate.probability(w["accel"], w["sample_rate_hz"], w["gyro"])
            if prob is not None:
                decision = ("tremor" if prob >= gate.tremor_at_or_above else
                            "not_tremor" if prob <= gate.not_tremor_at_or_below else "not_sure")
    return RawWindow(**w, spectrum=spectrum, model_version=gate.version if gate is not None and w["source"] == "watch" else None,
                     model_probability=None if prob is None else round(float(prob), 4), model_decision=decision)


def _visit(pid: str, days: int, change: date | None, tz_offset_minutes: int) -> VisitSummary:
    _known(pid)
    return visit.build(pid, store.history(pid), store.doses(pid), store.emergencies(pid, 500),
                       illustrative=store.illustrative(pid), days=days, tz_offset_minutes=tz_offset_minutes,
                       change_date=change)


@app.get("/v2/doctor/patients/{pid}/visit-summary", response_model=VisitSummary)
def doctor_visit_summary(pid: str, days: int = Query(28, ge=7, le=90), change: date | None = None,
                         tz_offset_minutes: int = Query(0, ge=-840, le=840), _: dict | None = Depends(doctor_file_access)):
    """One page for the visit: tremor time and share, by hour and after doses, wear, emergencies, and optionally
    before vs after a medication change (`change`, a local date). Findings are observations; caveats always come."""
    return _visit(pid, days, change, tz_offset_minutes)


@app.post("/v2/doctor/patients/{pid}/visit-export", response_class=Response)
def doctor_visit_export(pid: str, format: str = Query(pattern="^(pdf|html|csv)$"), days: int = Query(28, ge=7, le=90),
                        change: date | None = None, tz_offset_minutes: int = Query(0, ge=-840, le=840),
                        share: dict | None = Depends(doctor_file_access)):
    """The visit summary as a signed file: a one-page PDF, the interactive HTML report, or the daily totals as CSV."""
    s = _visit(pid, days, change, tz_offset_minutes)
    if format == "pdf":
        body, media = visit_pdf(s), "application/pdf"
    elif format == "csv":
        body, media = daily_csv(s), "text/csv"
    else:
        since = datetime.combine(s.period.start, datetime.min.time(), UTC) - timedelta(minutes=tz_offset_minutes)
        body, media = visit_html(s, store.history(pid, since=since), store.doses(pid)), "text/html"
    name = f"kineon-{pid}-{'daily' if format == 'csv' else 'visit'}-{s.period.end:%Y%m%d}.{format}"
    who = f"doctor_visit_export:{share['doctor_id']}" if share else "doctor_visit_export"
    return _signed_file(pid, body, media, f"visit-{format}", name, action=who)


@app.get("/v2/doctor/patients/{pid}/emergencies", response_model=list[Emergency])
def doctor_emergencies(pid: str, _: dict | None = Depends(doctor_file_access)):
    """The guardian emergencies, with how each ended (the patient's false alarm, a guardian's answer, or timeout)."""
    _end_quiet_emergencies(pid)
    return store.emergencies(pid, 50)


@app.get("/v2/doctor/patients/{pid}/timeline", response_model=Timeline)
def doctor2_timeline(pid: str, _: dict | None = Depends(doctor_file_access)):
    return _timeline(pid, archived=True)


@app.get("/v2/doctor/patients/{pid}/baseline", response_model=Baseline)
def doctor2_baseline(pid: str, _: dict | None = Depends(doctor_file_access)):
    return compute_baseline(pid, store.points(pid, archived=True))


@app.get("/v2/doctor/patients/{pid}/record", response_model=MedicalRecord)
def doctor2_record(pid: str, share: dict | None = Depends(doctor_file_access)):
    if share is not None and not share["share_record"]:
        raise HTTPException(status_code=403, detail="The patient did not share their medical record")
    return doctor_record(pid)


@app.get("/v2/doctor/patients/{pid}/status", response_model=MonitorStatus)
def doctor2_status(pid: str, _: dict | None = Depends(doctor_file_access)):
    return monitor_status(pid)


@app.get("/v2/doctor/patients/{pid}/guardians", response_model=list[GuardianInfo])
def doctor2_guardians(pid: str, _: dict | None = Depends(doctor_file_access)):
    """Who answers this patient's alerts: their answers are in the alert log."""
    return list_guardians(pid)


@app.post("/v2/doctor/patients/{pid}/report", response_model=Report)
def doctor2_report(pid: str, lang: Lang = "en", _: dict | None = Depends(doctor_file_access)):
    return _report(pid, lang, archived=True)


@app.post("/v2/doctor/patients/{pid}/export", response_class=Response)
def doctor2_export(pid: str, format: str = Query(pattern="^(pdf|csv|png)$"),
                   share: dict | None = Depends(doctor_file_access)):
    if share is not None:
        store.add_audit(pid, f"doctor_export:{share['doctor_id']}", None, format)
    return _export(pid, format, None, archived=True)


@app.get("/v2/doctor/patients/{pid}/review-queue", response_model=list[ReviewItem])
def doctor2_review_queue(pid: str, _: dict | None = Depends(doctor_file_access)):
    return store.uncertain(pid=pid, archived=True)


@app.post("/v2/doctor/patients/{pid}/review-queue/{item_id}")
def doctor2_verdict(pid: str, item_id: str, v: ReviewVerdict, _: dict | None = Depends(doctor_file_access)):
    if not (item_id.isdigit() and store.add_review(int(item_id), v, pid=pid)):
        raise HTTPException(status_code=404, detail="unknown review item")
