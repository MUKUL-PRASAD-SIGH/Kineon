"""History-aware detection, personal movement baselines, alerts with guardian verdicts, and the guided exam."""
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.schemas import MotionWindow, ScoreResult, TimelinePoint
from app.sense import exam, history
from app.sense.score import score_window
from tests.synth import FS, brushing, window

client = TestClient(main.app)
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _point(seconds: float, score: float | None, status: str = "ok") -> TimelinePoint:
    return TimelinePoint(at=T0 + timedelta(seconds=seconds),
                         result=ScoreResult(status=status, tremor_score=score, dominant_hz=5.0 if score else None))


def patient(pid):
    """Register a patient account for pid and return its auth headers."""
    r = client.post("/v2/auth/register", json={"email": f"{pid}@example.com", "password": "correct-horse",
                                                "role": "patient", "patient_id": pid})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def guardian_of(pid, patient_headers):
    r = client.post("/v2/auth/register", json={"email": f"g-{pid}@example.com", "password": "correct-horse",
                                                "role": "guardian"})
    g = {"Authorization": f"Bearer {r.json()['token']}"}
    code = client.post(f"/v2/patients/{pid}/guardian-invites", headers=patient_headers).json()["code"]
    assert client.post("/v2/guardian/links", json={"code": code}, headers=g).json()["patients"] == [pid]
    return g


def _body(pid, x, seconds, source="watch"):
    return {"patient_id": pid, "started_at": (T0 + timedelta(seconds=seconds)).isoformat(), "sample_rate_hz": FS,
            "accel": np.asarray(x).tolist(), "source": source}


# --- history: an episode needs several tremor windows close together, above the person's own level

def test_one_or_two_tremor_windows_are_not_an_episode():
    episode, bar, base = history.find_episode([_point(0, 60), _point(10, 5), _point(20, 60)])
    assert episode is None and bar == history.ABS_MIN_SCORE and base is None


def test_three_tremor_windows_within_two_minutes_are_an_episode():
    pts = [_point(i * 10, 60 if i in (0, 3, 6) else 5) for i in range(8)]
    episode, _, _ = history.find_episode(pts)
    assert episode is not None and episode.tremor_windows == 3 and episode.mean_score == 60


def test_windows_spread_beyond_the_lookback_are_not_an_episode():
    pts = [_point(0, 60), _point(100, 60), _point(250, 60)]
    assert history.find_episode(pts)[0] is None


def test_personal_baseline_raises_the_bar_for_someone_who_already_has_tremor():
    usual = [_point(i * 10, 40) for i in range(30)]  # this person's usual tremor score is 40
    same = usual + [_point(400 + i * 10, 44) for i in range(4)]
    worse = usual + [_point(400 + i * 10, 70) for i in range(4)]
    episode, bar, base = history.find_episode(same)
    assert episode is None and base == 40 and bar == 55
    assert history.find_episode(worse)[0] is not None


def test_refused_windows_never_count():
    pts = [_point(i * 10, None, status="insufficient_data") for i in range(6)]
    assert history.find_episode(pts)[0] is None


# --- alerts through the API

def test_sustained_tremor_opens_one_alert_that_a_guardian_resolves(monkeypatch):
    pid = "mon-alert"
    g = guardian_of(pid, patient(pid))
    tremor = window(tremor_hz=5, tremor_amp=0.1, seed=3)
    for i in range(3):
        client.post("/v1/windows", json=_body(pid, tremor, i * 10))
    assert client.get(f"/v2/patients/{pid}/status").status_code == 401
    status = client.get(f"/v2/patients/{pid}/status", headers=g).json()
    assert status["sustained"] and status["open_alerts"] == 1
    for i in range(3, 6):  # the same episode continues: no second alert
        client.post("/v1/windows", json=_body(pid, tremor, i * 10))
    (alert,) = client.get(f"/v2/patients/{pid}/alerts", headers=g).json()
    assert alert["status"] == "open" and alert["tremor_windows"] >= 3

    bad = {"verdict": "tremor_confirmed", "cause": "brushing"}
    assert client.post(f"/v2/alerts/{alert['id']}/verdict", json=bad, headers=g).status_code == 422
    v = {"verdict": "false_positive", "cause": "brushing", "note": "She was brushing her teeth",
         "medication_note": "Morning dose taken at 8", "reported_by": "patient"}
    stranger = patient("mon-stranger")
    assert client.post(f"/v2/alerts/{alert['id']}/verdict", json=v, headers=stranger).status_code == 403
    done = client.post(f"/v2/alerts/{alert['id']}/verdict", json=v, headers=g).json()
    assert done["status"] == "false_positive" and done["cause"] == "brushing" and done["resolved_at"]
    assert done["reported_by"] == "guardian"  # taken from the account, not from the request

    monkeypatch.setenv("KINEON_CLINIC_KEY", "clinic-secret")
    assert client.get(f"/v2/doctor/patients/{pid}/alerts").status_code == 401
    log = client.get(f"/v2/doctor/patients/{pid}/alerts", headers={"X-Clinic-Key": "clinic-secret"}).json()
    assert log[0]["note"] == "She was brushing her teeth" and log[0]["medication_note"] == "Morning dose taken at 8"


def test_phone_tests_and_quiet_windows_do_not_alert():
    pid = "mon-quiet"
    h = patient(pid)
    for i in range(4):
        client.post("/v1/windows", json=_body(pid, window(seed=i), i * 10))
        client.post("/v1/phone-test", json=_body(pid, window(tremor_hz=5, tremor_amp=0.1, seed=i), i * 10, "phone"))
    assert client.get(f"/v2/patients/{pid}/alerts", headers=h).json() == []
    assert client.post("/v2/alerts/nope/verdict", json={"verdict": "unsure"}, headers=h).status_code == 404


# --- personal movement baseline

def test_own_brushing_profile_stops_brushing_being_scored_as_tremor():
    pid = "mon-personal"
    h = patient(pid)
    brush = brushing(seed=1)
    assert score_window(brush, FS).status == "ok"  # the rules alone get this one wrong
    for s in range(100, 104):
        r = client.post(f"/v2/patients/{pid}/calibration",
                        json={"activity": "brushing", "window": _body(pid, brushing(seed=s), 0)}, headers=h)
        assert r.status_code == 200
    assert r.json()["ready"] == ["brushing"]
    result = client.post("/v1/windows", json=_body(pid, brush, 100)).json()
    assert result["status"] == "insufficient_data" and result["reason"] == "voluntary_movement"
    assert result["activity"] == "brushing"
    tremor = client.post("/v1/windows", json=_body(pid, window(tremor_hz=5, tremor_amp=0.1, seed=3), 110)).json()
    assert tremor["status"] == "ok"  # real tremor still gets through


def test_a_steady_rhythm_is_never_explained_away_even_if_mis_calibrated():
    pid = "mon-miscal"
    h = patient(pid)
    for s in range(4):  # someone wrongly records a tremor as "other"
        client.post(f"/v2/patients/{pid}/calibration",
                    json={"activity": "other", "window": _body(pid, window(tremor_hz=5, tremor_amp=0.1, seed=s), 0)},
                    headers=h)
    r = client.post("/v1/windows", json=_body(pid, window(tremor_hz=5, tremor_amp=0.1, seed=9), 50)).json()
    assert r["status"] == "ok"


def test_rest_cannot_be_calibrated_and_bad_windows_are_refused():
    pid = "mon-cal-rules"
    h = patient(pid)
    rest = client.post(f"/v2/patients/{pid}/calibration", json={"activity": "rest", "window": _body(pid, window(), 0)},
                       headers=h)
    assert rest.status_code == 422
    flat = client.post(f"/v2/patients/{pid}/calibration",
                       json={"activity": "writing", "window": _body(pid, np.zeros((500, 3)), 0)}, headers=h)
    assert flat.status_code == 422 and "no_motion_signal" in flat.json()["detail"]
    assert client.delete(f"/v2/patients/{pid}/calibration", headers=h).json()["windows"] == {}


# --- guided exam

def _w(x):
    return MotionWindow(patient_id="exam", started_at=T0, sample_rate_hz=FS, accel=np.asarray(x).tolist())


def test_displacement_and_amplitude_bands():
    assert exam.displacement_cm(0.0, 5) == 0
    # 0.1 g RMS at 5 Hz: 2 * sqrt(2) * 0.1 * 9.80665 / (2 pi 5)^2 m = 0.281 cm peak to peak
    assert exam.displacement_cm(0.1, 5) == pytest.approx(0.281, abs=0.001)
    assert [exam.amplitude_band(c, True) for c in (0.5, 2, 5, 12)] == [1, 2, 3, 4]
    assert exam.amplitude_band(5, False) == 0


def test_exam_finds_rest_predominant_tremor():
    p = exam.profile("exam", {"rest": [_w(window(tremor_hz=5, tremor_amp=0.2, seed=1))],
                              "posture": [_w(window(tremor_hz=5, tremor_amp=0.01, seed=2))]})
    assert p.activation == "rest_predominant"
    rest = next(c for c in p.conditions if c.condition == "rest")
    assert rest.present and rest.constancy_pct == 100 and rest.dominant_hz == pytest.approx(5, abs=0.5)
    assert "Kineon does not diagnose" in p.disclaimer


def test_exam_reports_frequency_shift_with_load_and_entrainment():
    posture = [_w(window(tremor_hz=8, tremor_amp=0.08, seed=1))]
    p = exam.profile("exam", {"posture": posture, "loaded": [_w(window(tremor_hz=6, tremor_amp=0.08, seed=2))],
                              "tapping": [_w(window(tremor_hz=4, tremor_amp=0.08, seed=3))]}, tapping_hz=4.0)
    assert p.load_frequency_shift_hz == pytest.approx(-2, abs=0.6) and p.entrains_to_tapping is True
    assert any("mechanical-reflex" in n for n in p.observations)
    steady = exam.profile("exam", {"posture": posture, "tapping": [_w(window(tremor_hz=8, tremor_amp=0.08, seed=4))]},
                          tapping_hz=4.0)
    assert steady.entrains_to_tapping is False


def test_exam_api_and_quiet_hands():
    quiet = {"rest": [_body("exam-api", window(seed=1), 0)], "posture": [_body("exam-api", window(seed=2), 10)]}
    h = patient("exam-api")
    assert client.post("/v2/patients/exam-api/exam", json={"windows": quiet}).status_code == 401
    r = client.post("/v2/patients/exam-api/exam", json={"windows": quiet}, headers=h).json()
    assert r["activation"] == "none_detected"
    assert client.post("/v2/patients/exam-api/exam", json={"windows": {}}, headers=h).status_code == 422
