import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.capture import Capture
from tests.synth import FS, window

client = TestClient(main.app)


def _window(pid="cap-p", seconds=10, tremor=False):
    x = window(seconds=seconds, tremor_hz=5 if tremor else None, tremor_amp=0.1 if tremor else 0.0)
    return {"patient_id": pid, "started_at": datetime.now(UTC).isoformat(), "sample_rate_hz": FS,
            "accel": x.tolist(), "source": "watch"}


def _lines(root, name=None):
    files = [root / name] if name else sorted(p for p in root.glob("*.ndjson") if p.name != "labels.ndjson")
    return [json.loads(line) for f in files for line in f.read_text().splitlines()]


@pytest.fixture
def capture_on(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "capture", Capture(str(tmp_path)))
    return tmp_path


def test_capture_is_off_by_default():
    assert not main.capture.enabled
    r = client.post("/v2/capture/label", json={"patient_id": "x", "participant": "p01", "session": "s1",
                                               "label": "rest"})
    assert r.status_code == 404


def test_windows_are_saved_with_the_current_label(capture_on):
    label = {"patient_id": "cap-p", "participant": "p01", "session": "s1", "label": "tremor_mimic"}
    assert client.post("/v2/capture/label", json=label).status_code == 200
    client.post("/v1/windows", json=_window(tremor=True), headers={"X-Watch-Upload-Id": "u1"})
    client.post("/v1/windows", json=_window(tremor=True), headers={"X-Watch-Upload-Id": "u2"})
    client.post("/v2/capture/label", json=label | {"label": "brushing"})
    client.post("/v1/phone-test", json=_window() | {"source": "phone"})

    rows = _lines(capture_on)
    assert [r["label"] for r in rows] == ["tremor_mimic", "tremor_mimic", "brushing"]
    assert [r["upload_id"] for r in rows] == ["u1", "u2", None]
    assert {r["participant"] for r in rows} == {"p01"}
    assert all("patient_id" not in r for r in rows)  # only the pseudonymous code leaves the server
    assert len(rows[0]["accel"]) == 500 and rows[0]["sample_rate_hz"] == FS
    state = client.get("/v2/capture/label", params={"patient_id": "cap-p"}).json()
    assert state["label"] == "brushing" and state["windows_recorded"] == 1

    changes = _lines(capture_on, "labels.ndjson")  # every change, timed, for relabelling by record time
    assert [c["label"] for c in changes] == ["tremor_mimic", "brushing"]
    assert {c["stream"] for c in changes} == {r["stream"] for r in rows} and "cap-p" not in json.dumps(changes)


def test_unlabelled_patients_are_saved_as_none(capture_on):
    client.post("/v1/windows", json=_window(pid="someone-else"))
    (row,) = _lines(capture_on)
    assert row["label"] == "none" and row["participant"] == "unassigned"


def test_scoring_is_unchanged_by_capture(capture_on):
    body = _window(tremor=True)
    on = client.post("/v1/windows", json=body).json()
    main.capture = Capture(None)
    off = client.post("/v1/windows", json=body).json()
    assert on == off


@pytest.mark.parametrize("bad", [{"participant": "Ravi Kumar"}, {"session": ""}, {"label": "tremor"}])
def test_label_rejects_names_and_unknown_labels(capture_on, bad):
    body = {"patient_id": "cap-p", "participant": "p01", "session": "s1", "label": "rest"} | bad
    assert client.post("/v2/capture/label", json=body).status_code == 422


def test_failed_write_does_not_fail_the_upload(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    monkeypatch.setattr(main, "capture", Capture(str(blocker / "capture")))
    assert client.post("/v1/windows", json=_window()).status_code == 200


@pytest.mark.parametrize("label", ["tremor_mimic", "postural_bottle", "none", "unsure"])
def test_look_alike_detail_is_refused_on_tremor_and_dropped_labels(capture_on, label):
    body = {"patient_id": "cap-p", "participant": "p01", "session": "s1", "label": label, "detail": "auto_rickshaw"}
    assert client.post("/v2/capture/label", json=body).status_code == 422


def test_look_alike_detail_is_saved_with_windows_and_label_changes(capture_on):
    body = {"patient_id": "cap-p", "participant": "p01", "session": "s1", "label": "other", "detail": "auto_rickshaw"}
    assert client.post("/v2/capture/label", json=body).json()["detail"] == "auto_rickshaw"
    client.post("/v1/windows", json=_window())
    (row,) = _lines(capture_on)
    (change,) = _lines(capture_on, "labels.ndjson")
    assert row["label"] == "other" and row["detail"] == "auto_rickshaw" and change["detail"] == "auto_rickshaw"


def test_tremor_variant_only_on_tremor_and_conditions_are_saved(capture_on):
    base = {"patient_id": "cap-p", "participant": "p01", "session": "s1"}
    assert client.post("/v2/capture/label", json=base | {"label": "brushing", "variant": "fast_fine"}).status_code == 422
    ok = base | {"label": "tremor_mimic", "variant": "during_movement", "wrist": "left", "dominant_hand": False,
                 "strap": "loose"}
    assert client.post("/v2/capture/label", json=ok).status_code == 200
    client.post("/v1/windows", json=_window(tremor=True))
    (row,) = _lines(capture_on)
    (change,) = _lines(capture_on, "labels.ndjson")
    for d in (row, change):
        assert (d["variant"], d["wrist"], d["dominant_hand"], d["strap"]) == ("during_movement", "left", False, "loose")


def test_a_restarted_backend_keeps_the_last_label(tmp_path):
    from app.capture import Capture
    from app.schemas import CaptureLabel
    before = Capture(str(tmp_path))
    before.set_label(CaptureLabel(patient_id="rig", participant="p03", session="s1", label="rest"))
    before.set_label(CaptureLabel(patient_id="rig", participant="p03", session="s1", label="brushing", wrist="left"))
    after = Capture(str(tmp_path))  # a new process reading the same folder
    s = after.state("rig")
    assert s is not None and (s.participant, s.session, s.label, s.wrist) == ("p03", "s1", "brushing", "left")
    assert after.state("someone-else") is None


def test_simulated_windows_are_scored_but_never_kept(capture_on):
    body = _window(pid=main.SIMULATED_PREFIX + "tremor", tremor=True)
    r = client.post("/v1/windows", json=body, headers={"X-Watch-Upload-Id": "sim-1"})
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert _lines(capture_on) == []  # not in the training capture
    assert main.store.points(body["patient_id"]) == []  # not in any history, so no baseline or alert either
