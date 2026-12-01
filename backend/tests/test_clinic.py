"""The clinic dashboard's routes: every reading with its ID, one reading's raw signal, and emergencies for a doctor."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

import app.main as main
from tests.synth import FS, window

client = TestClient(main.app)


def _shared(pid):
    p = client.post("/v2/auth/register", json={"email": f"{pid}@example.com", "password": "correct-horse",
                                                "role": "patient", "patient_id": pid}).json()["token"]
    d = client.post("/v2/auth/register", json={"email": f"dr-{pid}@example.com", "password": "correct-horse",
                                                "role": "doctor", "display_name": "Dr Test"}).json()["token"]
    code = client.post(f"/v2/patients/{pid}/doctor-invites", json={"access_days": 7, "share_record": False},
                       headers={"Authorization": f"Bearer {p}"}).json()["code"]
    assert client.post("/v2/doctor/links", json={"code": code}, headers={"Authorization": f"Bearer {d}"}).status_code == 200
    return {"Authorization": f"Bearer {d}"}


def _post(pid, x, seconds_ago, source="watch"):
    at = datetime.now(UTC) - timedelta(seconds=seconds_ago)
    body = {"patient_id": pid, "started_at": at.isoformat(), "sample_rate_hz": FS, "accel": x.tolist(), "source": source}
    assert client.post("/v1/windows", json=body).status_code == 200
    return at


def test_readings_have_ids_and_poll_from_the_last_one():
    dr = _shared("cl-read")
    for i in range(3):
        _post("cl-read", window(tremor_hz=5, tremor_amp=0.1, seed=i), 60 - 10 * i)
    rows = client.get("/v2/doctor/patients/cl-read/readings", headers=dr).json()
    assert len(rows) == 3 and rows[0]["at"] < rows[-1]["at"] and all(r["has_raw"] and r["source"] == "watch" for r in rows)
    newer = client.get("/v2/doctor/patients/cl-read/readings", params={"since": rows[-1]["at"]}, headers=dr).json()
    assert newer == []
    _post("cl-read", window(noise=0.0), 5)
    newer = client.get("/v2/doctor/patients/cl-read/readings", params={"since": rows[-1]["at"]}, headers=dr).json()
    assert len(newer) == 1 and newer[0]["result"]["reason"] == "no_motion_signal"
    latest = client.get("/v2/doctor/patients/cl-read/readings", params={"limit": 2}, headers=dr).json()
    assert [r["id"] for r in latest] == [rows[-1]["id"], newer[0]["id"]]


def test_a_reading_opens_its_raw_signal_and_spectrum():
    dr = _shared("cl-raw")
    _post("cl-raw", window(tremor_hz=5, tremor_amp=0.1), 30)
    rid = client.get("/v2/doctor/patients/cl-raw/readings", headers=dr).json()[0]["id"]
    raw = client.get(f"/v2/doctor/patients/cl-raw/readings/{rid}/raw", headers=dr).json()
    assert len(raw["accel"]) == 500 and raw["sample_rate_hz"] == FS and raw["result"]["status"] == "ok"
    peak = max(raw["spectrum"], key=lambda s: s[1])
    assert 4.5 <= peak[0] <= 5.5 and raw["spectrum"][-1][0] <= 25
    assert client.get("/v2/doctor/patients/cl-raw/readings/999999/raw", headers=dr).status_code == 404


def test_other_doctors_and_other_patients_see_nothing():
    dr = _shared("cl-mine")
    other = _shared("cl-theirs")
    _post("cl-mine", window(tremor_hz=5, tremor_amp=0.1), 30)
    rid = client.get("/v2/doctor/patients/cl-mine/readings", headers=dr).json()[0]["id"]
    assert client.get("/v2/doctor/patients/cl-mine/readings", headers=other).status_code == 403
    assert client.get(f"/v2/doctor/patients/cl-theirs/readings/{rid}/raw", headers=other).status_code == 404


def test_a_doctor_sees_the_emergencies_and_how_they_ended():
    dr = _shared("cl-em")
    for i in range(4):
        _post("cl-em", window(tremor_hz=5, tremor_amp=0.1, seed=i), 60 - 10 * i)
    ems = client.get("/v2/doctor/patients/cl-em/emergencies", headers=dr).json()
    assert len(ems) == 1 and ems[0]["state"] == "open"
