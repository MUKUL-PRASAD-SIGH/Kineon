"""Export a trained XGBoost ONNX model (with its .meta.json) as plain trees for the Rust NeuroSense scorer.

Run from backend/:  PYTHONPATH=. uv run --with onnx python ../scripts/export_neurosense_model.py data/models/<model>.onnx
Writes core/neurosense/model/tremor_model.json, which the crate embeds at build time. The Rust tests check that it
gives the same probabilities as onnxruntime (tests/fixtures/python_model.jsonl, from freeze_neurosense_model.py).
"""
import json
import sys
from pathlib import Path

import onnx
from onnx import helper

from app.sense.features import FEATURE_NAMES, FEATURE_VERSION

OUT = Path(__file__).resolve().parents[1] / "core/neurosense/model/tremor_model.json"


def main(path: str) -> None:
    model_path = Path(path)
    meta = json.loads(model_path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    if meta.get("kind") != "xgboost" or meta.get("feature_version") != FEATURE_VERSION or meta.get("features") != FEATURE_NAMES:
        raise SystemExit("need an xgboost model on the backend's current feature version")
    (node,) = [n for n in onnx.load(str(model_path)).graph.node if n.op_type == "TreeEnsembleClassifier"]
    a = {x.name: helper.get_attribute_value(x) for x in node.attribute}
    if a.get("post_transform", b"").decode() != "LOGISTIC":
        raise SystemExit(f"unexpected post_transform {a.get('post_transform')!r}")
    modes = [m.decode() for m in a["nodes_modes"]]
    if set(modes) - {"BRANCH_LT", "LEAF"}:
        raise SystemExit(f"unsupported node modes {set(modes)}")
    trees: dict[int, dict[int, dict]] = {}
    for i, tree in enumerate(a["nodes_treeids"]):
        n = {"leaf": modes[i] == "LEAF"}
        if not n["leaf"]:
            n.update(feature=a["nodes_featureids"][i], threshold=a["nodes_values"][i],
                     yes=a["nodes_truenodeids"][i], no=a["nodes_falsenodeids"][i],
                     missing_yes=bool(a["nodes_missing_value_tracks_true"][i]))
        trees.setdefault(tree, {})[a["nodes_nodeids"][i]] = n
    # Binary XGBoost exports one weight per leaf for class 1 (class 0 is its complement).
    for tree, node_id, cls, w in zip(a["class_treeids"], a["class_nodeids"], a["class_ids"], a["class_weights"]):
        if cls == 1 or len(set(a["class_ids"])) == 1:
            trees[tree][node_id]["value"] = w
    base = list(a.get("base_values", [0.0]))
    out = {
        "model_version": meta["model_version"],
        "feature_version": meta["feature_version"],
        "features": meta["features"],
        "not_tremor_at_or_below": meta["cutoffs"]["not_tremor_at_or_below"],
        "tremor_at_or_above": meta["cutoffs"]["tremor_at_or_above"],
        "base_score": base[-1],
        "synthetic_data": bool(meta.get("synthetic_data", False)),
        "licence": meta.get("licence"),
        # Each tree as a flat node list indexed by node id.
        "trees": [[trees[t][k] for k in range(len(trees[t]))] for t in sorted(trees)],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(out['trees'])} trees) from {meta['model_version']}")


if __name__ == "__main__":
    main(sys.argv[1])
