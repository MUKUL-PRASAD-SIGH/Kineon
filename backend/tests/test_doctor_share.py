"""Doctor accounts and the patient's consent share: one-time code, set days, optional medical record, revocable."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

import app.main as main
from app.sense import history
from tests.synth import window
from tests.test_monitoring import _body, guardian_of, patient

client = TestClient(main.app)


def doctor(name):
    r = client.post("/v2/auth/register", json={"email": f"{name}@clinic.example", "password": "correct-horse",
                                                "role": "doctor", "display_name": f"Dr {name}"})
    assert r.status_code == 201, r.text
    assert r.json()["account"]["role"] == "doctor" and r.json()["account"]["display_name"] == f"Dr {name}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


def share(pid, p, d, **body):
    inv = client.post(f"/v2/patients/{pid}/doctor-invites", json=body, headers=p)
    assert inv.status_code == 201, inv.text
    return client.post("/v2/doctor/links", json={"code": inv.json()["code"]}, headers=d)


def test_a_doctor_sees_nothing_until_the_patient_shares():
    pid = "ds-none"
    patient(pid)
    d = doctor("none")
    assert client.get("/v2/doctor/patients", headers=d).json() == []
    for path in ("timeline", "daily", "alerts", "guardians", "status"):
        assert client.get(f"/v2/doctor/patients/{pid}/{path}", headers=d).status_code == 403, path
    assert client.get(f"/v2/patients/{pid}/alerts", headers=d).status_code == 403  # not a guardian either


def test_the_patient_shares_with_a_code_and_the_doctor_sees_alerts_and_guardian_answers():
    pid = "ds-share"
    p = patient(pid)
    g = guardian_of(pid, p)
    d = doctor("share")
    inv = client.post(f"/v2/patients/{pid}/doctor-invites", json={"access_days": 30, "share_record": False}, headers=p)
    body = inv.json()
    assert body["access_days"] == 30 and not body["share_record"]
    assert "30 days" in body["consent"] and "medical record" not in body["consent"]
    assert client.post(f"/v2/patients/{pid}/doctor-invites", json={}, headers=g).status_code == 403  # patient only

    linked = client.post("/v2/doctor/links", json={"code": body["code"].lower()}, headers=d)
    assert linked.status_code == 200 and linked.json()["patient_id"] == pid and linked.json()["guardians"] == 1
    assert client.post("/v2/doctor/links", json={"code": body["code"]}, headers=d).status_code == 400  # single use
    assert client.post("/v2/doctor/links", json={"code": body["code"]}, headers=g).status_code == 403  # doctors only
    assert client.get("/v2/auth/me", headers=d).json()["patients"] == [pid]

    tremor = window(tremor_hz=5, tremor_amp=0.1, seed=3)
    for i in range(history.MIN_RECEIVED):
        client.post("/v1/windows", json=_body(pid, tremor, i * 10))
    (alert,) = client.get(f"/v2/patients/{pid}/alerts", headers=g).json()
    client.post(f"/v2/alerts/{alert['id']}/verdict", headers=g,
                json={"verdict": "tremor_confirmed", "note": "Shaking at rest after lunch"})

    (row,) = client.get("/v2/doctor/patients", headers=d).json()
    assert row["patient_id"] == pid and row["sustained"] and row["last_reading_at"]
    (seen,) = client.get(f"/v2/doctor/patients/{pid}/alerts", headers=d).json()
    assert seen["status"] == "tremor_confirmed" and seen["note"] == "Shaking at rest after lunch"
    assert [x["email"] for x in client.get(f"/v2/doctor/patients/{pid}/guardians", headers=d).json()] == \
        [f"g-{pid}@example.com"]
    assert len(client.get(f"/v2/doctor/patients/{pid}/timeline", headers=d).json()["points"]) == history.MIN_RECEIVED
    assert client.get(f"/v2/doctor/patients/{pid}/daily", headers=d).status_code == 200
    assert client.get(f"/v2/doctor/patients/{pid}/status", headers=d).json()["sustained"]
    assert client.get(f"/v2/doctor/patients/{pid}/record", headers=d).status_code == 403  # record not shared
    export = client.post(f"/v2/doctor/patients/{pid}/export?format=csv", headers=d)
    assert export.status_code == 200 and export.headers["X-Report-Digest"]

    # the patient and the guardian both see who the doctor is
    for h in (p, g):
        (doc,) = client.get(f"/v2/patients/{pid}/doctors", headers=h).json()
        assert doc["display_name"] == "Dr share" and not doc["share_record"]


def test_revoking_ends_access_at_once_and_only_the_patient_can():
    pid = "ds-revoke"
    p = patient(pid)
    g = guardian_of(pid, p)
    d = doctor("revoke")
    assert share(pid, p, d, share_record=True).status_code == 200
    doc_id = client.get(f"/v2/patients/{pid}/doctors", headers=p).json()[0]["doctor_id"]
    assert client.delete(f"/v2/patients/{pid}/doctors/{doc_id}", headers=g).status_code == 403
    assert client.delete(f"/v2/patients/{pid}/doctors/{doc_id}", headers=p).status_code == 204
    assert client.get(f"/v2/doctor/patients/{pid}/timeline", headers=d).status_code == 403
    assert client.get("/v2/doctor/patients", headers=d).json() == []
    assert client.get(f"/v2/patients/{pid}/doctors", headers=p).json() == []
    assert share(pid, p, d).status_code == 200  # a new code shares again
    assert client.get(f"/v2/doctor/patients/{pid}/timeline", headers=d).status_code == 200


def test_access_ends_after_the_agreed_days():
    pid = "ds-expire"
    p = patient(pid)
    d = doctor("expire")
    assert share(pid, p, d, access_days=1).status_code == 200
    with main.store._lock, main.store._db:
        main.store._db.execute("UPDATE doctor_shares SET expires_at = ? WHERE patient_id = ?",
                               ((datetime.now(UTC) - timedelta(minutes=1)).isoformat(), pid))
    assert client.get(f"/v2/doctor/patients/{pid}/timeline", headers=d).status_code == 403


def test_one_doctor_cannot_see_another_doctors_patient():
    pid = "ds-other"
    p = patient(pid)
    assert share(pid, p, doctor("mine")).status_code == 200
    assert client.get(f"/v2/doctor/patients/{pid}/alerts", headers=doctor("other")).status_code == 403


def test_the_clinic_key_still_opens_the_file(monkeypatch):
    pid = "ds-clinic"
    patient(pid)
    monkeypatch.setenv("KINEON_CLINIC_KEY", "clinic-secret")
    assert client.get(f"/v2/doctor/patients/{pid}/timeline").status_code == 401
    assert client.get(f"/v2/doctor/patients/{pid}/timeline", headers={"X-Clinic-Key": "clinic-secret"}).status_code == 200


def test_a_patient_account_still_needs_its_id_and_a_doctor_has_none():
    r = client.post("/v2/auth/register", json={"email": "x@clinic.example", "password": "correct-horse",
                                                "role": "doctor", "patient_id": "p1"})
    assert r.status_code == 422
