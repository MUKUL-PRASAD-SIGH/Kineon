"""The latest model decisions per patient id (/v2/model/recent), for checking a model live."""
from fastapi.testclient import TestClient

from app.main import app
from tests.synth import FS, window

client = TestClient(app)


def _post(pid, x, at, source="watch"):
    return client.post("/v1/windows", json={"patient_id": pid, "started_at": at, "sample_rate_hz": FS,
                                            "accel": x.tolist(), "source": source})


def test_recent_lists_each_window_newest_first_with_rules_and_final_answer():
    _post("recent-a", window(tremor_hz=5, tremor_amp=0.1), "2026-12-01T10:00:00Z")
    _post("recent-a", window(noise=0.0), "2026-12-01T10:00:10Z")  # flat: refused by the quality gate
    r = client.get("/v2/model/recent", params={"patient_id": "recent-a"}).json()
    assert [d["started_at"][:19] for d in r] == ["2026-12-01T10:00:10", "2026-12-01T10:00:00"]
    flat, tremor = r
    assert flat["decision"] == "quality" and flat["final_reason"] == "no_motion_signal"
    # No model loaded in tests, so the rules decide and say so.
    assert tremor["decision"] == "rules_only" and tremor["probability"] is None and tremor["rules_status"] == "ok"
    assert tremor["final_status"] == "ok" and tremor["final_score"] == tremor["rules_score"]


def test_recent_is_per_patient_and_limited():
    for i in range(3):
        _post("recent-b", window(tremor_hz=5, tremor_amp=0.1, seed=i), f"2026-12-01T11:00:{i}0Z")
    assert len(client.get("/v2/model/recent", params={"patient_id": "recent-b", "limit": 2}).json()) == 2
    assert client.get("/v2/model/recent", params={"patient_id": "nobody"}).json() == []
