from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.sense.model_gate import UNCERTAIN, ModelGate, load_gate
from app.sense.score import score_window
from tests.synth import FS, action_tremor, brushing, window

FIXTURES = Path(__file__).parent / "fixtures"
XGB = str(FIXTURES / "xgb_fixture.onnx")
SSL = str(FIXTURES / "ssl_fixture.onnx")
client = TestClient(main.app)


def test_no_model_means_rules_only():
    assert load_gate(None) == (None, None)
    assert load_gate("") == (None, None)
    assert client.get("/v2/model").json()["active"] is False


def test_bad_model_path_is_reported_not_fatal(tmp_path):
    gate, error = load_gate(str(tmp_path / "missing.onnx"))
    assert gate is None and "meta.json" in error


def test_feature_version_mismatch_is_refused(tmp_path):
    (tmp_path / "m.onnx").write_bytes((FIXTURES / "xgb_fixture.onnx").read_bytes())
    meta = (FIXTURES / "xgb_fixture.meta.json").read_text().replace('"feature_version": 2', '"feature_version": 1')
    (tmp_path / "m.meta.json").write_text(meta)
    gate, error = load_gate(str(tmp_path / "m.onnx"))
    assert gate is None and "feature version 1" in error


def test_xgboost_gate_scores_tremor_and_withholds_brushing():
    gate = ModelGate.load(XGB)
    tremor = window(tremor_hz=5, tremor_amp=0.1, seed=99)
    assert gate.probability(tremor, FS) >= gate.tremor_at_or_above
    assert gate.apply(tremor, FS, score_window(tremor, FS)) == score_window(tremor, FS)
    brush = brushing(seed=99)
    assert gate.probability(brush, FS) <= gate.not_tremor_at_or_below
    r = gate.apply(brush, FS, score_window(brush, FS))
    assert r.status == "insufficient_data" and r.reason == "voluntary_movement" and r.tremor_score is None


def test_quality_refusals_are_never_overridden():
    gate = ModelGate.load(XGB)
    flat = np.zeros((500, 3))
    rules = score_window(flat, FS)
    assert rules.reason == "no_motion_signal"
    assert gate.apply(flat, FS, rules) is rules


def test_model_can_score_a_window_the_rule_withheld():
    gate = ModelGate.load(SSL)
    x = action_tremor(seed=3) + np.array([0.2, 0.0, 0.0])  # the fixture reads a higher mean as tremor
    withheld = score_window(x, FS).model_copy(update={"status": "insufficient_data", "reason": "voluntary_movement",
                                                      "tremor_score": None})
    forced = gate.apply(x, FS, withheld)
    assert forced.status == "ok" and forced.tremor_score is not None
    assert forced == score_window(x, FS, classify=False)


@pytest.mark.parametrize("shift, expected", [(0.0, UNCERTAIN), (-0.2, "voluntary_movement")])
def test_ssl_gate_three_way(shift, expected):
    gate = ModelGate.load(SSL)
    x = window(tremor_hz=5, tremor_amp=0.1, seed=1) + np.array([shift, 0.0, 0.0])
    r = gate.apply(x, FS, score_window(x, FS))
    assert r.status == "insufficient_data" and r.reason == expected


def test_ssl_gate_leaves_short_windows_to_the_rules():
    gate = ModelGate.load(SSL)
    x = window(seconds=6, tremor_hz=5, tremor_amp=0.1)
    rules = score_window(x, FS)
    assert gate.probability(x, FS) is None and gate.apply(x, FS, rules) is rules


def test_api_uses_gate_for_watch_only_and_reports_it(monkeypatch):
    monkeypatch.setattr(main, "gate", ModelGate.load(XGB))
    info = client.get("/v2/model").json()
    assert info["active"] and info["model_version"] == "xgb-fixture" and info["synthetic_data"] is True
    body = {"patient_id": "gate-p", "started_at": datetime.now(UTC).isoformat(), "sample_rate_hz": FS,
            "accel": brushing(seed=99).tolist(), "source": "watch"}
    assert client.post("/v1/windows", json=body).json()["reason"] == "voluntary_movement"
    phone = client.post("/v1/phone-test", json=body | {"source": "phone"}).json()
    assert phone == score_window(np.array(body["accel"]), FS).model_dump()
