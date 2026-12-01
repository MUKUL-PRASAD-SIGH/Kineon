"""Importing public datasets into the training pipeline (scripts/import_pads.py)."""
import csv
import importlib.util
import json
from pathlib import Path

import numpy as np

from tests.synth import window

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pads = _load("import_pads")
bts = _load("build_training_set")


def _fake_pads(root: Path):
    (root / "patients").mkdir(parents=True)
    (root / "movement" / "timeseries").mkdir(parents=True)
    people = {"001": ("Healthy", "Right"), "002": ("Parkinson's", "Left"), "003": ("Healthy", "Left")}
    for pid, (condition, hand) in people.items():
        (root / "patients" / f"patient_{pid}.json").write_text(
            json.dumps({"id": pid, "condition": condition, "handedness": hand}))
        for task, seconds in (("Relaxed1", 10.24), ("DrinkGlas", 20.48)):
            for wrist in ("LeftWrist", "RightWrist"):
                n = int(seconds * 100)  # PADS is 100 Hz; synth.window is 50 Hz, so stretch it to n samples
                acc = np.resize(window(seconds=seconds, tremor_hz=5 if condition != "Healthy" else None,
                                       tremor_amp=0.1), (n, 3))
                t = np.arange(n) / 100.0
                rows = np.column_stack([t, acc, np.zeros((n, 3))])
                np.savetxt(root / "movement" / "timeseries" / f"{pid}_{task}_{wrist}.txt", rows, delimiter=",")


def test_pads_healthy_controls_become_not_tremor_and_patients_are_skipped(tmp_path):
    root, out = tmp_path / "pads", tmp_path / "capture"
    _fake_pads(root)
    c = pads.convert(root, out)
    assert c["people"] == 2 and c["skipped_not_healthy"] == 1
    assert c["windows"] == 2 * 2 * (1 + 2)  # 2 people x 2 wrists x (one 10.24 s + two from 20.48 s)
    lines = [json.loads(x) for x in (out / "pads_healthy.ndjson").read_text().splitlines()]
    assert {x["participant"] for x in lines} == {"pads001", "pads003"}
    assert all(x["dataset"] == "pads" and x["label"] in ("rest", "other") for x in lines)
    assert {x["detail"] for x in lines} == {"pads_relaxed", "pads_drink_glass"}
    right_handed = [x for x in lines if x["participant"] == "pads001"]
    assert {(x["wrist"], x["dominant_hand"]) for x in right_handed} == {("left", False), ("right", True)}
    assert len(lines[0]["accel"]) == 1024 and len(lines[0]["gyro"][0]) == 3

    m = bts.build(out, tmp_path / "training")
    rows = list(csv.DictReader((tmp_path / "training" / "windows.csv").open()))
    assert m["datasets"] == {"pads": len(rows)} and all(r["y"] == "0" for r in rows)
    assert m["sample_rate_hz"]["median"] == 100.0


def test_answered_alerts_become_training_windows(tmp_path):
    from datetime import UTC, datetime, timedelta

    from app.schemas import AlertVerdict, Episode, MotionWindow
    from app.sense.score import score_window
    from app.store.db import Store
    exp = _load("export_alert_windows")
    store = Store()
    t0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
    alerts = []
    for pid in ("fp-patient", "real-patient", "shiver-patient"):
        for i in range(3):
            x = window(tremor_hz=5, tremor_amp=0.1, seed=i)
            w = MotionWindow(patient_id=pid, started_at=t0 + timedelta(seconds=10 * i), sample_rate_hz=50,
                             accel=x.tolist(), source="watch")
            store.add_score(pid, w.started_at, score_window(x, 50), raw=w)
        e = Episode(started_at=t0, ended_at=t0 + timedelta(seconds=20), windows=3, tremor_windows=3,
                    mean_score=44, threshold=20)
        alerts.append(store.record_episode(pid, e, 600)[0])
    store.resolve_alert(alerts[0].id, AlertVerdict(verdict="false_positive", cause="electric_toothbrush"))
    store.resolve_alert(alerts[1].id, AlertVerdict(verdict="tremor_confirmed"))
    store.resolve_alert(alerts[2].id, AlertVerdict(verdict="false_positive", cause="cold_or_shivering"))

    c = exp.export(store, tmp_path / "out")
    lines = [json.loads(x) for x in (tmp_path / "out" / "alert_windows.ndjson").read_text().splitlines()]
    assert c["alerts_used"] == 1 and c["windows"] == 3 and c["skipped_alerts"] == 2
    assert {(x["label"], x["detail"]) for x in lines} == {("brushing", "electric_toothbrush")}
    assert all("fp-patient" not in json.dumps(x) for x in lines)  # hashed participant code only

    c2 = exp.export(store, tmp_path / "out2", include_confirmed=True)
    assert c2["windows"] == 6
    m = bts.build(tmp_path / "out2", tmp_path / "training")
    assert m["tremor_windows"] == 3 and m["datasets"] == {"alerts": 6}
