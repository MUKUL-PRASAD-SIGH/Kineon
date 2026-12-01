"""Clinical replay (app/clinical.py): a recorded case plays through the watch path. Synthetic cases only: the real
cases are public patient data and stay out of the repo and the tests."""
import json
from datetime import UTC, datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import clinical
from app.sense import history
from tests.synth import FS, window
from tests.test_monitoring import guardian_of, patient

client = TestClient(main.app)
SOURCE = {"dataset": "Synthetic", "citation": "test", "licence": "CC0", "url": "https://example.com"}


def _case(tmp_path, cid, tremor):
    w = window(tremor_hz=5, tremor_amp=0.1, seed=3) if tremor else window(seed=4)
    c = {"id": cid, "title": "t", "person": "p", "description": "d", "source": SOURCE, "sample_rate_hz": FS,
         "window_s": 10.0,
         "windows": [{"offset_s": i * 10.0, "exercise": "rest", "clinician_grade": 2 if tremor else 0,
                      "accel": np.asarray(w).tolist()} for i in range(history.MIN_RECEIVED + 2)]}
    (tmp_path / f"{cid}.json").write_text(json.dumps(c))


@pytest.fixture
def cases(tmp_path, monkeypatch):
    _case(tmp_path, "case-tremor", True)
    _case(tmp_path, "case-quiet", False)
    monkeypatch.setenv("KINEON_CLINICAL_CASES", str(tmp_path))
    monkeypatch.setenv("KINEON_CLINICAL_REPLAY", "1")
    yield
    clinical.wait_all()


def test_replay_is_off_unless_switched_on(cases, monkeypatch):
    monkeypatch.delenv("KINEON_CLINICAL_REPLAY")
    h = patient("cr-off")
    assert client.get("/v2/clinical-cases", headers=h).json() == []
    r = client.post("/v2/patients/cr-off/clinical-replay", json={"case_id": "case-tremor"}, headers=h)
    assert r.status_code == 403 and "KINEON_CLINICAL_REPLAY" in r.json()["detail"]


def test_cases_list_their_source_and_clinician_grades(cases):
    got = {c["id"]: c for c in client.get("/v2/clinical-cases", headers=patient("cr-list")).json()}
    assert got["case-tremor"]["clinician_tremor_windows"] == history.MIN_RECEIVED + 2
    assert got["case-quiet"]["clinician_tremor_windows"] == 0
    assert got["case-tremor"]["source"]["licence"] == "CC0"


def test_a_tremor_case_alerts_the_guardian_like_watch_windows_would(cases):
    pid = "cr-tremor"
    g = guardian_of(pid, patient(pid))
    before = datetime.now(UTC)
    r = client.post(f"/v2/patients/{pid}/clinical-replay", json={"case_id": "case-tremor", "seconds_between": 0},
                    headers=g)
    assert r.status_code == 201 and r.json()["label"] == clinical.REPLAY_LABEL
    clinical.wait_all()
    s = client.get(f"/v2/patients/{pid}/clinical-replay", headers=g).json()
    assert not s["running"] and s["played"] == s["total"] == history.MIN_RECEIVED + 2 and s["error"] is None
    assert s["clinician_tremor_played"] == s["total"]
    status = client.get(f"/v2/patients/{pid}/status", headers=g).json()
    assert status["sustained"] and status["open_alerts"] == 1
    points = main.store.history(pid)
    assert len(points) == s["total"]
    assert max(p.at for p in points) <= datetime.now(UTC)  # played fast: dated back, never in the future
    assert (points[-1].at - points[0].at).total_seconds() == 10 * (s["total"] - 1)  # the recording's own spacing
    assert min(p.at for p in points) < before


def test_a_quiet_case_raises_nothing(cases):
    pid = "cr-quiet"
    h = patient(pid)
    client.post(f"/v2/patients/{pid}/clinical-replay", json={"case_id": "case-quiet", "seconds_between": 0},
                headers=h)
    clinical.wait_all()
    status = client.get(f"/v2/patients/{pid}/status", headers=h).json()
    assert not status["concern"] and not status["sustained"] and status["open_alerts"] == 0


def test_one_replay_at_a_time_and_it_can_be_stopped(cases):
    pid = "cr-stop"
    h = patient(pid)
    first = client.post(f"/v2/patients/{pid}/clinical-replay", json={"case_id": "case-tremor"}, headers=h)
    assert first.status_code == 201
    again = client.post(f"/v2/patients/{pid}/clinical-replay", json={"case_id": "case-quiet"}, headers=h)
    assert again.status_code == 409
    stopped = client.delete(f"/v2/patients/{pid}/clinical-replay", headers=h).json()
    assert not stopped["running"] and stopped["played"] < stopped["total"]


def test_unknown_cases_paths_and_strangers_are_refused(cases):
    h = patient("cr-refuse")
    for cid in ("nope", "../case-tremor", "case-tremor/.."):
        r = client.post("/v2/patients/cr-refuse/clinical-replay", json={"case_id": cid}, headers=h)
        assert r.status_code == 404, cid
    stranger = patient("cr-stranger")
    r = client.post("/v2/patients/cr-refuse/clinical-replay", json={"case_id": "case-tremor"}, headers=stranger)
    assert r.status_code == 403
    assert client.get("/v2/patients/cr-refuse/clinical-replay", headers=h).status_code == 404
