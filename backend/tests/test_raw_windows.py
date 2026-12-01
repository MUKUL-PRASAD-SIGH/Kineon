"""Raw windows are kept with their scores so they can be exported for analysis."""
import csv
import gzip
import importlib.util
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app, store
from app.schemas import MotionWindow, ScoreResult
from app.store.db import Store, pack_xyz, unpack_xyz
from tests.synth import FS, window

client = TestClient(app)


def _body(pid, x, at="2026-11-30T09:00:00Z", source="watch"):
    return {"patient_id": pid, "started_at": at, "sample_rate_hz": FS, "accel": x.tolist(), "source": source}


def test_pack_round_trip_keeps_float32_precision():
    xyz = [(0.1, -0.2, 1.0), (0.00012, 0.5, 0.98)]
    for a, b in zip(unpack_xyz(pack_xyz(xyz)), xyz):
        assert all(abs(p - q) < 1e-6 for p, q in zip(a, b))


def test_scored_and_refused_windows_are_both_kept():
    client.post("/v1/windows", json=_body("raw-a", window(tremor_hz=5, tremor_amp=0.1)))
    client.post("/v1/windows", json=_body("raw-a", window(noise=0.0), at="2026-11-30T09:01:00Z"))
    rows = store.raw_windows("raw-a")
    assert [r["status"] for r in rows] == ["ok", "insufficient_data"]
    assert rows[0]["n"] == len(rows[0]["accel"]) == 500 and rows[0]["source"] == "watch"


def test_phone_test_window_is_kept():
    client.post("/v1/phone-test", json=_body("raw-b", window(seconds=30, tremor_hz=6, tremor_amp=0.1), source="phone"))
    assert [r["source"] for r in store.raw_windows("raw-b")] == ["phone"]


def test_duplicate_watch_upload_is_kept_once():
    body = _body("raw-c", window(tremor_hz=5, tremor_amp=0.1))
    for _ in range(2):
        client.post("/v1/windows", json=body, headers={"X-Watch-Upload-Id": "same-window"})
    assert len(store.raw_windows("raw-c")) == 1


def test_export_writes_windows_and_samples(tmp_path: Path):
    spec = importlib.util.spec_from_file_location("export_windows", Path(__file__).parents[2] / "scripts/export_windows.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    s = Store()
    w = MotionWindow(patient_id="x", started_at=datetime(2026, 11, 30, tzinfo=UTC), sample_rate_hz=FS,
                     accel=window(seconds=2).tolist())
    s.add_score("x", w.started_at, ScoreResult(status="insufficient_data", reason="too_short"), raw=w)
    assert mod.export(s, tmp_path, "x") == (1, 100)
    with open(tmp_path / "windows.csv") as f:
        assert next(csv.DictReader(f))["reason"] == "too_short"
    with gzip.open(tmp_path / "samples.csv.gz", "rt") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 100 and rows[1]["t_s"] == "0.0200"
