"""Capture the backend's v2 features, model probability and gated result for Rust parity (tests/model_reference.rs).

Run from backend/ with the model that core/neurosense/model/tremor_model.json was exported from:
  PYTHONPATH=. uv run python ../scripts/freeze_neurosense_model.py data/models/<model>.onnx
Synthetic windows only. Samples are rounded to micro-units first so both sides read identical numbers.
"""
import json
import sys
from pathlib import Path

import numpy as np

from app.sense.features import vector
from app.sense.model_gate import ModelGate
from app.sense.score import score_window
from tests.synth import FS, action_tremor, brushing, eating, walking, window, writing


def parkinson_like(seed, hz=5.0, amp=0.16, seconds=10, fs=FS):
    """The same shape as TremorKit SyntheticSignal.parkinsonLike (not the same random sequence)."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * fs)) / fs
    phase = 2 * np.pi * np.cumsum(hz + 0.05 * np.sin(2 * np.pi * 0.1 * t + rng.uniform(0, 6))) / fs
    s = amp * (1 + 0.15 * np.sin(2 * np.pi * 0.3 * t + rng.uniform(0, 6))) * np.sin(phase)
    a = rng.normal(0, 0.006, (len(t), 3))
    a[:, 2] += 1.0
    a += s[:, None] * np.array([0.8, 0.5, 0.3])
    g = rng.normal(0, 0.02, (len(t), 3)) + (4.6 * s)[:, None] * np.array([0.3, 0.9, 0.3])
    return a, g


def gyro_for(accel, seed, gain=3.0):
    """A plausible rotation trace for an accel-only synthetic window: its motion, mixed across axes, plus noise."""
    rng = np.random.default_rng(seed)
    d = accel - accel.mean(axis=0)
    mix = np.array([[0.2, 0.9, 0.1], [0.7, 0.1, 0.4], [0.1, 0.3, 0.8]])
    return gain * d @ mix + rng.normal(0, 0.02, accel.shape)


def main(model_path):
    gate = ModelGate.load(model_path)
    root = Path(__file__).resolve().parents[1] / "core/neurosense/tests/fixtures"
    pd_a, pd_g = parkinson_like(1)
    fast_a, fast_g = parkinson_like(2, hz=6.5, amp=0.25, fs=100)
    slow_a, slow_g = parkinson_like(3, hz=4.0, amp=0.08, fs=30)
    short_a, short_g = parkinson_like(4, seconds=6)
    cases = [
        ("parkinson_like", pd_a, pd_g, FS),
        ("parkinson_like_no_gyro", pd_a, None, FS),
        ("fast_tremor_100hz", fast_a, fast_g, 100.0),
        ("slow_small_tremor_30hz", slow_a, slow_g, 30.0),
        ("short_6s", short_a, short_g, FS),
        ("odd_length", pd_a[:501], pd_g[:501], FS),
        ("rest_tremor", window(tremor_hz=5, tremor_amp=0.06), None, FS),
        ("action_tremor", (x := action_tremor()), gyro_for(x, 5), FS),
        ("brushing", (x := brushing()), gyro_for(x, 6), FS),
        ("writing", (x := writing()), gyro_for(x, 7), FS),
        ("walking", (x := walking()), gyro_for(x, 8), FS),
        ("eating", (x := eating()), gyro_for(x, 9), FS),
        ("quiet", (x := window(noise=0.01, seed=1)), gyro_for(x, 10), FS),
        ("flat", window(noise=0.0), None, FS),
        ("too_short", pd_a[:200], pd_g[:200], FS),
    ]
    with (root / "python_model.jsonl").open("w", encoding="utf-8") as file:
        for name, accel, gyro, fs in cases:
            a_micro = np.rint(np.asarray(accel) * 1e6).astype(np.int64)
            g_micro = None if gyro is None else np.rint(np.asarray(gyro) * 1e6).astype(np.int64)
            a = a_micro / 1e6
            g = None if g_micro is None else g_micro / 1e6
            feats = vector(a, fs, g)
            rules = score_window(a, fs)
            final = gate.apply(a, fs, rules, gyro=g).model_dump()
            fixture = dict(
                name=name, sample_rate_hz=fs, accel_micro_g=a_micro.tolist(),
                gyro_micro_rad_s=None if g_micro is None else g_micro.tolist(),
                features=[None if np.isnan(v) else float(v) for v in feats],
                probability=gate.probability(a, fs, g), expected=final,
            )
            file.write(json.dumps(fixture, separators=(",", ":")) + "\n")
            print(f"{name:24} p={fixture['probability']:.4f} -> {final['status']} {final['reason'] or ''} {final['tremor_score'] or ''}")


if __name__ == "__main__":
    main(sys.argv[1])
