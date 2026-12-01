"""Personal movement baseline: each person's own everyday movements, recorded under normal conditions.

Brushing teeth looks different on every wrist. If a person's own brushing (or writing, stirring...) has been
recorded while someone watched, a later window that matches that profile closely is not called tremor, even
when the shared model or the rules would. The window is then withheld as `voluntary_movement`.

Safety rules, because a real tremor must never be explained away:
- Rest is never calibrated: for someone with rest tremor, their "normal rest" would be the tremor itself.
- A window with a perfectly steady rhythm (envelope_cv below STEADY_RHYTHM_CV and frequency drift below
  STEADY_DRIFT_HZ) is never suppressed. Brushing and writing wander; tremor holds steady.
- An activity needs MIN_WINDOWS calibration windows before it is used.
shortcut: MATCH_Z and the steady-rhythm limits are guesses from synthetic signals. Tune on real recordings.
"""
import math

import numpy as np

from app.sense.features import FEATURE_NAMES

MIN_WINDOWS = 3
MATCH_Z = 2.0            # root-mean-square z-distance to an activity's profile that counts as "the same movement"
STEADY_RHYTHM_CV = 0.15  # below this envelope variation the rhythm is tremor-steady
STEADY_DRIFT_HZ = 0.3
# Features that describe the shape of a movement rather than just its size.
SHAPE_FEATURES = ["dominant_hz", "peak_concentration", "frequency_drift_hz", "spectral_entropy", "envelope_cv",
                  "zero_crossing_cv", "low_to_tremor_ratio", "axis_dominance", "gravity_angle_drift_deg",
                  "low_rms_g", "tremor_rms_g"]
LOG_FEATURES = {"low_rms_g", "tremor_rms_g", "low_to_tremor_ratio"}  # compared on a log scale
ACTIVITY_NAMES = {"brushing": "brushing", "writing": "writing", "walking": "walking", "eating": "eating"}
_INDEX = [FEATURE_NAMES.index(f) for f in SHAPE_FEATURES]


def _shape(vector: np.ndarray) -> np.ndarray:
    v = np.asarray(vector, dtype=float)[_INDEX]
    for i, name in enumerate(SHAPE_FEATURES):
        if name in LOG_FEATURES:
            v[i] = math.log10(max(v[i], 1e-4))
    return v


def profiles(calibration: dict[str, list[np.ndarray]]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """activity -> (mean, spread) of its shape features, for activities with enough windows."""
    out = {}
    for activity, vectors in calibration.items():
        if len(vectors) < MIN_WINDOWS:
            continue
        x = np.array([_shape(v) for v in vectors])
        mean = x.mean(axis=0)
        spread = np.maximum(x.std(axis=0), 0.15 * np.abs(mean) + 0.02)  # a floor: few windows understate spread
        out[activity] = (mean, spread)
    return out


def steady_rhythm(features: dict[str, float]) -> bool:
    return features["envelope_cv"] < STEADY_RHYTHM_CV and features["frequency_drift_hz"] < STEADY_DRIFT_HZ


def match(features: dict[str, float], calibration: dict[str, list[np.ndarray]]) -> tuple[str, float] | None:
    """(activity, distance) of the closest personal movement within MATCH_Z, or None."""
    if steady_rhythm(features):
        return None
    x = _shape(np.array([features[k] for k in FEATURE_NAMES]))
    best = None
    for activity, (mean, spread) in profiles(calibration).items():
        z = float(np.sqrt(np.mean(((x - mean) / spread) ** 2)))
        if z <= MATCH_Z and (best is None or z < best[1]):
            best = (activity, round(z, 2))
    return best
