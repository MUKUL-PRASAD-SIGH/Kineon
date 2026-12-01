"""Build the tiny ONNX models the model-gate tests load. Re-run only when features.py or the export format changes.

cd backend && PYTHONPATH=. uv run --with xgboost --with onnxmltools --with onnx python tests/fixtures/make_model_fixtures.py

xgb_fixture: a real XGBoost model, exported the way the Colab notebook exports, trained on synthetic windows.
ssl_fixture: a stand-in with the fine-tuned ssl-wearables interface ((N, 3, 300) in, 2 logits out) whose answer is
easy to steer in tests: tremor probability = sigmoid(30 * (mean of the window - 1/3)).
Both are marked synthetic and mean nothing about real tremor.
"""
import json
from pathlib import Path

import numpy as np
import onnx
import xgboost as xgb
from onnx import TensorProto, helper
from onnxmltools import convert_xgboost
from onnxmltools.convert.common.data_types import FloatTensorType

from app.sense.features import FEATURE_NAMES, FEATURE_VERSION, vector
from tests.synth import FS, action_tremor, brushing, eating, walking, window, writing

HERE = Path(__file__).parent


def xgb_fixture():
    tremor = [window(tremor_hz=hz, tremor_amp=a, seed=s) for s in range(8) for hz, a in ((4.5, 0.08), (6, 0.15))]
    tremor += [action_tremor(seed=s) for s in range(8)]
    other = [f(seed=s) for s in range(8) for f in (brushing, writing, walking, eating)]
    other += [window(seed=s) for s in range(8)]
    x = np.array([vector(w, FS) for w in tremor + other], dtype=np.float32)
    y = np.array([1] * len(tremor) + [0] * len(other))
    model = xgb.XGBClassifier(n_estimators=20, max_depth=2, learning_rate=0.3, random_state=0).fit(x, y)
    onx = convert_xgboost(model, initial_types=[("features", FloatTensorType([None, len(FEATURE_NAMES)]))],
                          target_opset=15)
    (HERE / "xgb_fixture.onnx").write_bytes(onx.SerializeToString())
    meta = {"model_version": "xgb-fixture", "kind": "xgboost", "feature_version": FEATURE_VERSION,
            "features": FEATURE_NAMES, "cutoffs": {"not_tremor_at_or_below": 0.3, "tremor_at_or_above": 0.7},
            "synthetic_data": True}
    (HERE / "xgb_fixture.meta.json").write_text(json.dumps(meta, indent=2) + "\n")


def ssl_fixture():
    x = helper.make_tensor_value_info("accel_30hz", TensorProto.FLOAT, ["n", 3, 300])
    out = helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["n", 2])
    nodes = [
        helper.make_node("ReduceMean", ["accel_30hz"], ["m"], axes=[1, 2], keepdims=1),  # (n, 1, 1)
        helper.make_node("Flatten", ["m"], ["mf"], axis=1),                                # (n, 1)
        helper.make_node("Sub", ["mf", "third"], ["d"]),
        helper.make_node("Mul", ["d", "gain"], ["t"]),
        helper.make_node("Mul", ["t", "zero"], ["z"]),
        helper.make_node("Concat", ["z", "t"], ["logits"], axis=1),
    ]
    consts = [helper.make_tensor("third", TensorProto.FLOAT, [], [1 / 3]),
              helper.make_tensor("gain", TensorProto.FLOAT, [], [30.0]),
              helper.make_tensor("zero", TensorProto.FLOAT, [], [0.0])]
    graph = helper.make_graph(nodes, "ssl_fixture", [x], [out], initializer=consts)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    onnx.checker.check_model(model)
    (HERE / "ssl_fixture.onnx").write_bytes(model.SerializeToString())
    meta = {"model_version": "ssl-fixture", "kind": "ssl-wearables harnet10 fine-tuned",
            "cutoffs": {"not_tremor_at_or_below": 0.3, "tremor_at_or_above": 0.7}, "synthetic_data": True}
    (HERE / "ssl_fixture.meta.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    xgb_fixture()
    ssl_fixture()
    print("wrote", sorted(p.name for p in HERE.glob("*_fixture.*")))
