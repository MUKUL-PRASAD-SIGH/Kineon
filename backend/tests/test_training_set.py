"""The capture -> training-set builder in scripts/build_training_set.py."""
import importlib.util
import json
from pathlib import Path

import numpy as np

from app.sense.features import FEATURE_NAMES
from tests.synth import FS, brushing, window

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_training_set.py"
spec = importlib.util.spec_from_file_location("build_training_set", SCRIPT)
bts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bts)


def _line(label, accel, participant="p01", upload_id=None, fs=FS):
    return json.dumps({"participant": participant, "session": "s1", "label": label, "source": "watch",
                       "upload_id": upload_id, "started_at": f"2026-12-01T09:00:{abs(hash(upload_id)) % 60:02d}Z",
                       "sample_rate_hz": fs, "accel": np.asarray(accel).tolist(), "gyro": None})


def test_build_drops_duplicates_unlabelled_and_bad_quality(tmp_path):
    cap = tmp_path / "capture"
    cap.mkdir()
    tremor = window(tremor_hz=5, tremor_amp=0.1, seed=1)
    lines = [
        _line("tremor_mimic", tremor, upload_id="a"),
        _line("tremor_mimic", tremor, upload_id="a"),           # outbox retry
        _line("brushing", brushing(seed=1), "p02", upload_id="b"),
        _line("none", tremor, upload_id="c"),                   # between activities
        _line("unsure", tremor, upload_id="d"),
        _line("rest", np.zeros((500, 3)), upload_id="e"),       # flat: off the wrist
        _line("rest", window(seconds=6, seed=2), upload_id="f"),  # scored by rules, too short for ssl
        "not json",
    ]
    (cap / "2026-12-01.ndjson").write_text("\n".join(lines) + "\n")
    m = bts.build(cap, tmp_path / "out")

    assert m["windows_kept"] == 3 and m["tremor_windows"] == 1 and m["ssl_windows"] == 2
    assert m["dropped"] == {"duplicate_upload": 1, "label_none": 1, "label_unsure": 1,
                            "quality_no_motion_signal": 1, "ssl_only_too_short": 1, "unreadable_line": 1}
    import csv
    rows = list(csv.DictReader((tmp_path / "out" / "windows.csv").open()))
    assert [r["label"] for r in rows] == ["tremor_mimic", "brushing", "rest"]
    assert [r["y"] for r in rows] == ["1", "0", "0"]
    assert set(FEATURE_NAMES) <= set(rows[0])
    ssl = np.load(tmp_path / "out" / "windows_ssl.npz")
    assert ssl["X"].shape == (2, 3, 300) and ssl["X"].dtype == np.float32
    assert list(ssl["window_id"]) == [rows[0]["window_id"], rows[1]["window_id"]]
    assert abs(float(np.median(np.linalg.norm(ssl["X"][0], axis=0))) - 1.0) < 0.1  # still in g, gravity kept


def test_ssl_window_resamples_ten_seconds_to_300_samples():
    x = bts.ssl_input(np.tile(np.arange(600.0)[:, None], (1, 3)), 50.0)  # 12 s: only the first 10 s are used
    assert x.shape == (3, 300)
    assert x[0, 0] == 0 and abs(x[0, -1] - 498.33) < 0.1
    assert bts.ssl_input(np.zeros((400, 3)), 50.0) is None  # 8 s


def test_windows_are_labelled_by_when_they_were_recorded(tmp_path):
    """A watch window can arrive after the label changed; it must keep the label in force when it was recorded."""
    cap = tmp_path / "capture"
    cap.mkdir()
    changes = [("09:00:00", "brushing"), ("09:01:00", "none"), ("09:01:05", "tremor_mimic")]
    (cap / "labels.ndjson").write_text("".join(
        json.dumps({"set_at": f"2026-12-01T{t}+00:00", "stream": "s1", "participant": "p01", "session": "s1",
                    "label": lab}) + "\n" for t, lab in changes))

    def win(start, arrival_label, uid):
        return json.dumps({"stream": "s1", "participant": "p01", "session": "s1", "label": arrival_label,
                           "upload_id": uid, "started_at": f"2026-12-01T{start}+00:00", "sample_rate_hz": FS,
                           "accel": brushing(seed=4).tolist(), "gyro": None})

    (cap / "2026-12-01.ndjson").write_text("\n".join([
        win("09:00:30", "tremor_mimic", "late"),    # recorded while brushing, arrived after the switch
        win("09:00:55", "brushing", "straddle"),    # 09:00:55-09:01:05 crosses the change at 09:01:00
        win("08:59:00", "brushing", "early"),       # before any label was set
        win("09:01:10", "tremor_mimic", "ontime"),
    ]) + "\n")
    m = bts.build(cap, tmp_path / "out")
    import csv
    rows = list(csv.DictReader((tmp_path / "out" / "windows.csv").open()))
    assert [r["label"] for r in rows] == ["brushing", "tremor_mimic"]
    assert m["relabelled_by_record_time"] == 1
    assert m["dropped"]["label_unknown_or_changed_during_window"] == 2


def test_look_alikes_are_never_tremor(tmp_path):
    cap = tmp_path / "capture"
    cap.mkdir()
    lines = [_line("other", brushing(seed=5), upload_id="a"), _line("tremor_mimic", window(tremor_hz=5, tremor_amp=0.1),
                                                                    upload_id="b")]
    rows = [json.loads(x) for x in lines]
    rows[0]["detail"] = "auto_rickshaw"
    rows[1]["detail"] = "auto_rickshaw"  # a hand-edited file: tremor with a look-alike tag must not be trained on
    (cap / "2026-12-01.ndjson").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    m = bts.build(cap, tmp_path / "out")
    import csv
    (row,) = list(csv.DictReader((tmp_path / "out" / "windows.csv").open()))
    assert row["detail"] == "auto_rickshaw" and row["y"] == "0"
    assert m["look_alikes"] == {"other:auto_rickshaw": 1}
    assert m["dropped"]["look_alike_detail_on_tremor_label"] == 1
    assert m["sample_rate_hz"]["median"] == 50.0


def test_calibration_takes_only_everyday_movements_of_one_person(tmp_path):
    spec2 = importlib.util.spec_from_file_location("calibrate_from_capture", SCRIPT.parent / "calibrate_from_capture.py")
    cal = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(cal)
    assert cal.activity_for("rest", None) is None and cal.activity_for("tremor_mimic", None) is None
    assert cal.activity_for("other", "rolling_roti") == "cooking" and cal.activity_for("other", "auto_rickshaw") is None
    cap = tmp_path / "capture"
    cap.mkdir()
    lines = [_line("brushing", brushing(seed=1), "p01", "a"), _line("rest", window(seed=1), "p01", "b"),
             _line("tremor_mimic", window(tremor_hz=5, tremor_amp=0.1), "p01", "c"),
             _line("writing", brushing(seed=2), "p02", "d")]
    (cap / "2026-12-01.ndjson").write_text("\n".join(lines) + "\n")
    chosen = cal.select(cap, "p01")
    assert [a for a, _ in chosen] == ["brushing"]
