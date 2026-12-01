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
    # Decimated to the watch's 50 Hz and marked gravity-free (PADS is Apple's user acceleration).
    assert len(lines[0]["accel"]) == 512 and len(lines[0]["gyro"][0]) == 3
    assert all(x["sample_rate_hz"] == 50.0 and x["gravity_removed"] for x in lines)

    m = bts.build(out, tmp_path / "training")
    rows = list(csv.DictReader((tmp_path / "training" / "windows.csv").open()))
    assert m["datasets"] == {"pads": len(rows)} and all(r["y"] == "0" for r in rows)
    assert m["sample_rate_hz"]["median"] == 50.0
    assert all(r["gravity_angle_drift_deg"] == "nan" for r in rows)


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


def test_pads_v1_task_names_are_imported(tmp_path):
    root, out = tmp_path / "pads", tmp_path / "capture"
    _fake_pads(root)
    for f in (root / "movement" / "timeseries").glob("*_Relaxed1_*.txt"):
        f.rename(f.with_name(f.name.replace("_Relaxed1_", "_Relaxed_")))  # PADS v1.0.0 names the task "Relaxed"
    pads.convert(root, out)
    lines = [json.loads(x) for x in (out / "pads_healthy.ndjson").read_text().splitlines()]
    assert "pads_relaxed" in {x["detail"] for x in lines}


def test_weak_tremor_keeps_only_clear_patient_tremor_from_rest_and_arms_out(tmp_path):
    root, out = tmp_path / "pads", tmp_path / "capture"
    _fake_pads(root)  # patient 002 (Parkinson's) has a 5 Hz tremor in both tasks
    c = pads.convert(root, out, weak_tremor=True)
    lines = [json.loads(x) for x in (out / "pads_healthy.ndjson").read_text().splitlines()]
    patient = [x for x in lines if x["participant"] == "pads002"]
    # Relaxed1 (rest) is kept as weak tremor; DrinkGlas is not a rest or arms-out task, so it is skipped.
    assert patient and all(x["label"] == "tremor_pads_weak" and x["detail"] is None for x in patient)
    assert {x["session"] for x in patient} == {"relaxed1"}
    assert c["weak_tremor_windows"] == len(patient)
    m = bts.build(out, tmp_path / "training")
    rows = list(csv.DictReader((tmp_path / "training" / "windows.csv").open()))
    assert {r["y"] for r in rows if r["participant"] == "pads002"} == {"1"}
    assert {r["y"] for r in rows if r["participant"] != "pads002"} == {"0"}


def test_ssl_input_has_gravity_for_gravity_free_windows(tmp_path):
    # ssl-wearables expects ~1 g; PADS (Apple user acceleration) has none, so the builder adds it for the ssl input.
    root, out = tmp_path / "pads", tmp_path / "capture"
    _fake_pads(root)
    lines = []
    pads.convert(root, out)
    for f in out.glob("*.ndjson"):
        for line in f.read_text().splitlines():
            d = json.loads(line)
            d["accel"] = (np.asarray(d["accel"]) - np.array([0, 0, 1.0])).tolist()  # remove the fake gravity in synth data
            lines.append(json.dumps(d))
    (out / "pads_healthy.ndjson").write_text("\n".join(lines) + "\n")
    bts.build(out, tmp_path / "training")
    x = np.load(tmp_path / "training" / "windows_ssl.npz")["X"]
    magnitude = np.median(np.linalg.norm(x, axis=1))
    assert 0.9 < magnitude < 1.1
