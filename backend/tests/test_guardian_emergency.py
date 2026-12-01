"""Guardian emergencies: about a minute of tremor opens one, with the patient's location; the patient can call it a
false alarm; a simulation opens a simulated one and keeps nothing; the guardian app reads it all from /live."""
from datetime import UTC, datetime, timedelta

import numpy as np
from fastapi.testclient import TestClient

import app.main as main
from tests.synth import FS, brushing, window

client = TestClient(main.app)


def _accounts(pid):
    r = client.post("/v2/auth/register", json={"email": f"{pid}@example.com", "password": "correct-horse",
                                                "role": "patient", "patient_id": pid})
    p = {"Authorization": f"Bearer {r.json()['token']}"}
    r = client.post("/v2/auth/register", json={"email": f"g-{pid}@example.com", "password": "correct-horse",
                                                "role": "guardian"})
    g = {"Authorization": f"Bearer {r.json()['token']}"}
    code = client.post(f"/v2/patients/{pid}/guardian-invites", headers=p).json()["code"]
    client.post("/v2/guardian/links", json={"code": code}, headers=g)
    return p, g


def _post(pid, x, seconds_ago):
    at = datetime.now(UTC) - timedelta(seconds=seconds_ago)
    body = {"patient_id": pid, "started_at": at.isoformat(), "sample_rate_hz": FS,
            "accel": np.asarray(x).tolist(), "source": "watch"}
    assert client.post("/v1/windows", json=body).status_code == 200


def _tremor_minute(pid, start_ago=60, n=4):
    for i in range(n):
        _post(pid, window(tremor_hz=5, tremor_amp=0.1, seed=i), start_ago - 10 * i)


def _live(pid, g):
    r = client.get(f"/v2/patients/{pid}/live", headers=g)
    assert r.status_code == 200, r.text
    return r.json()


def _share_location(pid, p):
    loc = {"latitude": 12.9716, "longitude": 77.5946, "accuracy_m": 15, "at": datetime.now(UTC).isoformat()}
    assert client.post(f"/v2/patients/{pid}/location", json=loc, headers=p).status_code == 204


def test_a_minute_of_tremor_opens_an_emergency_with_the_location():
    p, g = _accounts("em-open")
    _share_location("em-open", p)
    assert _live("em-open", g)["emergency"] is None  # no emergency: the location is not shown
    _tremor_minute("em-open")
    live = _live("em-open", g)
    e = live["emergency"]
    assert live["state"] == "emergency" and e["state"] == "open" and not e["simulated"]
    assert e["tremor_windows"] >= 3 and e["peak_score"] > 10 and 4.5 <= e["dominant_hz"] <= 5.5
    assert e["location"]["latitude"] == 12.9716
    assert live["reading"]["result"]["status"] == "ok" and not live["reading_simulated"]
    assert live["watch_seen_at"] is not None


def test_one_or_two_tremor_windows_are_only_watching():
    _, g = _accounts("em-watch")
    _tremor_minute("em-watch", n=2)
    live = _live("em-watch", g)
    assert live["state"] == "watching" and live["emergency"] is None


def test_brushing_never_opens_an_emergency():
    _, g = _accounts("em-brush")
    for i in range(6):
        _post("em-brush", brushing(seed=i), 60 - 10 * i)
    live = _live("em-brush", g)
    # Without a model (tests run on the rules) a brushing stroke can pass as tremor now and then, so the guardian may
    # see "watching"; what matters is that no emergency opens.
    assert live["emergency"] is None and live["state"] != "emergency"


def test_the_patient_can_call_it_a_false_alarm_and_it_does_not_reopen_at_once():
    p, g = _accounts("em-false")
    _tremor_minute("em-false")
    eid = _live("em-false", g)["emergency"]["id"]
    assert client.post(f"/v2/emergencies/{eid}/false-alarm", json={"reason": "brushing teeth"}, headers=g).status_code == 403
    r = client.post(f"/v2/emergencies/{eid}/false-alarm", json={"reason": "brushing teeth"}, headers=p)
    assert r.status_code == 200 and r.json()["state"] == "false_alarm" and r.json()["resolved_by"] == "patient"
    live = _live("em-false", g)
    assert live["state"] != "emergency" and live["emergency"]["state"] == "false_alarm"
    assert live["emergency"]["reason"] == "brushing teeth" and live["emergency"]["location"] is None
    _tremor_minute("em-false", start_ago=35)  # more of it right after: the guardian is not alarmed again
    assert _live("em-false", g)["emergency"]["id"] == eid
    assert client.post(f"/v2/emergencies/{eid}/false-alarm", json={}, headers=p).status_code == 409


def test_a_guardian_can_answer_and_strangers_see_nothing():
    _, g = _accounts("em-answer")
    _, other = _accounts("em-other")
    _tremor_minute("em-answer")
    eid = _live("em-answer", g)["emergency"]["id"]
    assert client.get("/v2/patients/em-answer/live", headers=other).status_code == 403
    assert client.post(f"/v2/emergencies/{eid}/answer", json={"verdict": "confirmed"}, headers=other).status_code == 403
    r = client.post(f"/v2/emergencies/{eid}/answer", json={"verdict": "confirmed", "note": "called, she is fine"}, headers=g)
    assert r.json()["state"] == "confirmed" and r.json()["resolved_by"] == "guardian"
    assert client.get("/v2/patients/em-answer/emergencies", headers=g).json()[0]["note"] == "called, she is fine"


def test_a_quiet_emergency_ends_by_itself(monkeypatch):
    _, g = _accounts("em-quiet")
    _tremor_minute("em-quiet")
    monkeypatch.setattr(main, "EMERGENCY_QUIET_END_S", 0)
    e = _live("em-quiet", g)["emergency"]
    assert e["state"] == "ended" and e["resolved_by"] == "timeout"


def test_a_simulation_opens_a_simulated_emergency_and_keeps_nothing():
    _, g = _accounts("em-sim")
    for i in range(4):
        _post("simulated-em-sim", window(tremor_hz=5, tremor_amp=0.1, seed=i), 40 - 10 * i)
    live = _live("em-sim", g)
    assert live["state"] == "emergency" and live["emergency"]["simulated"] and live["reading_simulated"]
    assert main.store.points("em-sim") == [] and main.store.points("simulated-em-sim") == []
    assert live["watch_seen_at"] is None  # no real watch window has ever arrived


def test_only_the_patient_shares_a_location():
    p, g = _accounts("em-loc")
    loc = {"latitude": 1, "longitude": 2, "at": datetime.now(UTC).isoformat()}
    assert client.post("/v2/patients/em-loc/location", json=loc, headers=g).status_code == 403
    assert client.post("/v2/patients/em-loc/location", json={**loc, "latitude": 200}, headers=p).status_code == 422


def test_a_guardian_sees_the_recent_readings_but_not_simulated_ones():
    p, g = _accounts("em-past")
    _, stranger = _accounts("em-past-other")
    _tremor_minute("em-past", n=2)
    _post("simulated-em-past", window(tremor_hz=5, tremor_amp=0.1), 5)
    r = client.get("/v2/patients/em-past/readings", params={"hours": 1}, headers=g)
    assert r.status_code == 200 and len(r.json()) == 2 and r.json()[0]["at"] < r.json()[1]["at"]
    assert client.get("/v2/patients/em-past/readings", headers=stranger).status_code == 403
    assert client.get("/v2/patients/em-past/readings", params={"hours": 48}, headers=g).status_code == 422


def test_a_minute_of_tremor_counts_even_when_newer_windows_arrived_first():
    _, g = _accounts("em-order")
    _post("em-order", window(noise=0.004), 5)  # the newest window arrives first
    _tremor_minute("em-order", start_ago=90)
    assert _live("em-order", g)["emergency"]["state"] == "open"


def test_an_old_backlog_never_wakes_the_guardian():
    _, g = _accounts("em-backlog")
    _tremor_minute("em-backlog", start_ago=1800)  # uploaded half an hour late
    assert _live("em-backlog", g)["emergency"] is None


def test_tremor_at_the_patients_usual_level_is_not_an_emergency():
    _, g = _accounts("em-chronic")
    for i in range(25):  # an hour ago and before: this person's usual tremor, scored around the same level
        _post("em-chronic", window(tremor_hz=5, tremor_amp=0.1, seed=100 + i), 3600 + 60 * i)
    _tremor_minute("em-chronic")  # the same tremor now
    assert _live("em-chronic", g)["emergency"] is None
    for i in range(4):  # clearly stronger than usual
        _post("em-chronic", window(tremor_hz=5, tremor_amp=0.4, seed=200 + i), 25 - 5 * i)
    assert _live("em-chronic", g)["emergency"]["state"] == "open"
