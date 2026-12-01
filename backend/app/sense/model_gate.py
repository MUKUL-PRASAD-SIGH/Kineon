"""Model gate: a trained classifier decides tremor / not tremor / not sure, between the quality checks and the score.

Off unless KINEON_MODEL points to an exported .onnx file with its .meta.json beside it (both come from
notebooks/kineon_training_colab.ipynb). Without it, scoring is exactly the rules in score.py.

The gate never overrides a quality refusal and never invents a score:
  p >= tremor cutoff      -> the window is scored as today (even if the voluntary-movement rule would withhold it)
  p <= not-tremor cutoff  -> insufficient_data, reason voluntary_movement
  otherwise               -> insufficient_data, reason uncertain_activity
The model is locked: it only changes when a new file, tested against the current one, is deployed.
"""
import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.schemas import ScoreResult
from app.sense.features import FEATURE_NAMES, FEATURE_VERSION, ssl_input, vector
from app.sense.score import QUALITY_REASONS, score_window

UNCERTAIN = "uncertain_activity"
log = logging.getLogger(__name__)


@dataclass
class ModelGate:
    version: str
    kind: str              # "xgboost" (features in) or "ssl" (30 Hz window in)
    not_tremor_at_or_below: float
    tremor_at_or_above: float
    synthetic: bool
    meta: dict
    _session: object
    _input: str

    @classmethod
    def load(cls, model_path: str) -> "ModelGate":
        import onnxruntime as ort  # imported here so a backend without a model never loads it

        path = Path(model_path)
        meta_path = path.with_suffix(".meta.json")
        if not path.is_file() or not meta_path.is_file():
            raise ValueError(f"need {path} and {meta_path}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        kind = "xgboost" if meta.get("kind") == "xgboost" else "ssl" if "ssl" in str(meta.get("kind")) else None
        if kind is None:
            raise ValueError(f"unknown model kind {meta.get('kind')!r}")
        if kind == "xgboost" and (meta.get("feature_version") != FEATURE_VERSION or meta.get("features") != FEATURE_NAMES):
            raise ValueError(f"model was trained on feature version {meta.get('feature_version')}, "
                             f"the backend computes version {FEATURE_VERSION}: retrain or deploy a matching model")
        cut = meta["cutoffs"]
        lo, hi = float(cut["not_tremor_at_or_below"]), float(cut["tremor_at_or_above"])
        if not 0 <= lo < hi <= 1:
            raise ValueError(f"cutoffs must satisfy 0 <= {lo} < {hi} <= 1")
        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        return cls(version=str(meta.get("model_version", path.stem)), kind=kind, not_tremor_at_or_below=lo,
                   tremor_at_or_above=hi, synthetic=bool(meta.get("synthetic_data", False)), meta=meta,
                   _session=session, _input=session.get_inputs()[0].name)

    def probability(self, accel, fs: float, gyro=None) -> float | None:
        """Probability of tremor, or None when this model cannot read the window (then the rules decide)."""
        if self.kind == "xgboost":
            x = vector(accel, fs, gyro).astype(np.float32)[None, :]
            outputs = self._session.run(None, {self._input: x})
            probs = outputs[-1]
            if isinstance(probs, list):  # an ONNX ZipMap: [{0: p0, 1: p1}]
                return float(probs[0][1])
            return float(np.asarray(probs)[0, 1])
        x = ssl_input(accel, fs)
        if x is None:
            return None
        logits = np.asarray(self._session.run(None, {self._input: x[None]})[0], dtype=float)[0]
        e = np.exp(logits - logits.max())
        return float(e[1] / e.sum())

    def apply(self, accel, fs: float, rules: ScoreResult, gyro=None) -> ScoreResult:
        if rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS:
            return rules
        try:
            p = self.probability(accel, fs, gyro)
        except Exception:  # a broken model must not take scoring down with it
            log.exception("model %s failed; falling back to the rules", self.version)
            return rules
        if p is None:
            return rules
        if p >= self.tremor_at_or_above:
            return rules if rules.status == "ok" else score_window(accel, fs, classify=False)
        reason = "voluntary_movement" if p <= self.not_tremor_at_or_below else UNCERTAIN
        return ScoreResult(status="insufficient_data", reason=reason, activity=rules.activity)


def load_gate(model_path: str | None) -> tuple[ModelGate | None, str | None]:
    """(gate, error). No path: no gate, no error. A bad file is reported, and scoring falls back to the rules."""
    if not model_path:
        return None, None
    try:
        gate = ModelGate.load(model_path)
    except Exception as e:  # report any load failure instead of refusing to start the backend
        log.error("KINEON_MODEL not loaded, using the rules: %s", e)
        return None, str(e)
    log.warning("model gate active: %s (%s)%s", gate.version, gate.kind,
                " - trained on SYNTHETIC data" if gate.synthetic else "")
    if gate.tremor_at_or_above >= 1.0:
        log.warning("model %s has tremor cutoff 1.0: it will never answer tremor", gate.version)
    return gate, None
