import math

import numpy as np
import pytest

from app.sense.features import FEATURE_NAMES, FEATURE_VERSION, extract, vector
from tests.synth import FS, action_tremor, brushing, walking, window, writing

ACCEL_FEATURES = [k for k in FEATURE_NAMES if not k.startswith("gyro")]


def test_names_are_stable_and_versioned():
    assert FEATURE_VERSION == 2
    assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES)) == 15
    assert FEATURE_NAMES[:6] == ["low_rms_g", "tremor_rms_g", "hf_rms_g", "dominant_hz",
                                 "peak_concentration", "frequency_drift_hz"]


@pytest.mark.parametrize("x", [np.zeros((500, 3)), np.ones((500, 3)), np.ones((5, 3)), np.zeros((0, 3)),
                               window(seconds=0.5), np.full((500, 3), np.nan)])
def test_flat_short_and_bad_input_give_finite_accel_features(x):
    d = extract(x, FS)
    assert list(d) == FEATURE_NAMES
    assert all(math.isfinite(d[k]) for k in ACCEL_FEATURES)


def test_gyro_features_are_missing_without_gyro_and_present_with_it():
    x = window(tremor_hz=5, tremor_amp=0.1)
    assert all(math.isnan(extract(x, FS)[k]) for k in ("gyro_tremor_rms", "gyro_to_accel_ratio"))
    d = extract(x, FS, gyro=x - x.mean(axis=0))
    assert d["gyro_tremor_rms"] > 0 and d["gyro_to_accel_ratio"] > 0


def test_steady_tremor_is_narrow_and_finds_its_frequency():
    d = extract(window(tremor_hz=5, tremor_amp=0.1, seed=1), FS)
    assert d["dominant_hz"] == pytest.approx(5.0, abs=0.5)
    assert d["peak_concentration"] > 0.9 and d["frequency_drift_hz"] < 0.3


@pytest.mark.parametrize("seed", range(5))
def test_brushing_wanders_more_than_tremor(seed):
    tremor = [extract(action_tremor(seed=seed), FS), extract(window(tremor_hz=5, tremor_amp=0.1, seed=seed), FS)]
    brush = extract(brushing(seed=seed), FS)
    for t in tremor:
        assert brush["envelope_cv"] > 2 * t["envelope_cv"]
        assert brush["spectral_entropy"] > t["spectral_entropy"]


def test_orientation_does_not_change_spectral_features():
    x = brushing(seed=2)
    theta = 0.7
    rot = np.array([[np.cos(theta), -np.sin(theta), 0], [np.sin(theta), np.cos(theta), 0], [0, 0, 1]])
    a, b = extract(x, FS), extract(x @ rot.T, FS)
    for k in ("tremor_rms_g", "dominant_hz", "peak_concentration", "envelope_cv", "gravity_angle_drift_deg"):
        assert a[k] == pytest.approx(b[k], rel=1e-6, abs=1e-9)


def test_vector_matches_dict_order():
    x = writing(seed=1)
    d, v = extract(x, FS), vector(x, FS)
    assert v.shape == (len(FEATURE_NAMES),)
    assert np.allclose([d[k] for k in ACCEL_FEATURES], v[: len(ACCEL_FEATURES)])


def test_walking_is_low_frequency_heavy():
    assert extract(walking(seed=1), FS)["low_to_tremor_ratio"] > 1.0
