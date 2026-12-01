"""Write a fake capture folder so the training pipeline and the Colab notebook can be tested end to end.

Run from backend/:  PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic

Every line is marked "synthetic": true and participants are syn01, syn02, ... Results on this data mean nothing
about real tremor: it only proves the code runs. Never mix it into a real training set.
"""
import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from tests.synth import FS, action_tremor, brushing, eating, walking, window, writing


def _t(seconds=10):
    return np.arange(int(seconds * FS)) / FS


def stirring(seed, **_):
    rng = np.random.default_rng(seed)
    t, hz = _t(), rng.uniform(1.2, 2.0)
    x = window(seed=seed, noise=0.01)
    x[:, 0] += 0.3 * np.sin(2 * np.pi * hz * t)
    x[:, 1] += 0.3 * np.cos(2 * np.pi * hz * t)
    x += 0.08 * np.sin(2 * np.pi * 3 * hz * t + rng.uniform(0, 6))[:, None] * rng.uniform(0.3, 1, 3)
    return x


def waving(seed, **_):
    rng = np.random.default_rng(seed)
    t = _t()
    f = 2.5 + np.cumsum(rng.normal(0, 0.05, len(t)))
    x = window(seed=seed, noise=0.01)
    x += 0.8 * np.sin(2 * np.pi * np.cumsum(f) / FS)[:, None] * np.array([1.0, 0.2, 0.3])
    return x


def typing(seed, **_):
    rng = np.random.default_rng(seed)
    t = _t()
    x = window(seed=seed, noise=0.004)
    for start in rng.uniform(0, 9.8, 40):  # key taps: short, small wrist jolts
        m = (t >= start) & (t < start + 0.15)
        x[m] += 0.03 * np.sin(2 * np.pi * rng.uniform(4, 8) * t[m])[:, None] * rng.uniform(0.3, 1, 3)
    return x


def vehicle(seed, **_):
    """A ride: slow sway plus broadband road vibration that reaches into the tremor band."""
    from scipy.signal import butter, sosfiltfilt
    rng = np.random.default_rng(seed)
    t = _t()
    x = window(seed=seed, noise=0.01)
    x += 0.15 * np.sin(2 * np.pi * 0.5 * t)[:, None] * np.array([0.3, 0.3, 1.0])
    road = sosfiltfilt(butter(4, [6, 14], btype="band", fs=FS, output="sos"), rng.normal(size=(len(t), 3)), axis=0)
    return x + 0.05 * road / road.std()


def tremor_mimic(seed, hz, amp, **_):
    rng = np.random.default_rng(seed)
    x = window(tremor_hz=hz + rng.normal(0, 0.2), tremor_amp=amp, seed=seed)
    return x * (1 + 0.05 * np.sin(2 * np.pi * 0.2 * _t()))[:, None]  # imitated tremor is not perfectly steady


GENERATORS = {
    "rest": lambda seed, **_: window(seed=seed, noise=0.004),
    "tremor_mimic": tremor_mimic,
    "postural_bottle": lambda seed, hz, amp, **_: action_tremor(seed=seed, hz=hz + 2, amp=amp * 0.5),
    "brushing": lambda seed, **_: brushing(seed=seed),
    "writing": lambda seed, **_: writing(seed=seed),
    "stirring": stirring,
    "walking": lambda seed, **_: walking(seed=seed, hz=1.6 + (seed % 5) * 0.1),
    "waving": waving,
    "typing": typing,
    "other": lambda seed, **_: eating(seed=seed),
}


TREMOR = ("tremor_mimic", "postural_bottle")
VARIANTS = ("slow_fine", "slow_large", "fast_fine", "fast_large")

# Tagged look-alikes: (label, detail) -> generator. Always not-tremor labels.
LOOK_ALIKES = {
    ("other", "auto_rickshaw"): vehicle,
    ("other", "eating_with_hand"): lambda seed, **_: eating(seed=seed),
}


def _rotation(rng):
    q = rng.normal(size=4)
    q /= np.linalg.norm(q)
    a, b, c, d = q
    return np.array([[a*a+b*b-c*c-d*d, 2*(b*c-a*d), 2*(b*d+a*c)],
                     [2*(b*c+a*d), a*a-b*b+c*c-d*d, 2*(c*d-a*b)],
                     [2*(b*d-a*c), 2*(c*d+a*b), a*a-b*b-c*c+d*d]])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--participants", type=int, default=6)
    ap.add_argument("--sessions", type=int, default=2)
    ap.add_argument("--windows", type=int, default=4, help="10 s windows per label per session")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 12, 1, 9, tzinfo=UTC)
    path = args.out_dir / "2026-12-01.ndjson"
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for p in range(1, args.participants + 1):
            prng = np.random.default_rng(1000 + p)
            rot = _rotation(prng)  # each participant wears the watch a little differently
            person = {"hz": prng.uniform(4.0, 6.5), "amp": prng.uniform(0.05, 0.2)}
            for s in range(1, args.sessions + 1):
                tasks = [(label, None, make) for label, make in GENERATORS.items()]
                tasks += [(label, detail, make) for (label, detail), make in LOOK_ALIKES.items()]
                for i, (label, detail, make) in enumerate(tasks):
                    for k in range(args.windows):
                        seed = p * 100_000 + s * 1000 + i * 50 + k
                        accel = make(seed=seed, **person) @ rot.T
                        line = {"capture_version": 1, "synthetic": True, "participant": f"syn{p:02d}",
                                "session": f"s{s}", "label": label, "detail": detail,
                                "variant": VARIANTS[k % len(VARIANTS)] if label in TREMOR else None,
                                "wrist": "left" if s == 1 else "right", "dominant_hand": s == 1,
                                "strap": "snug" if s == 1 else "loose", "route": "windows", "source": "watch",
                                "upload_id": f"syn-{seed}", "started_at": (start + timedelta(seconds=10 * n)).isoformat(),
                                "sample_rate_hz": FS, "accel": np.round(accel, 5).tolist(), "gyro": None}
                        f.write(json.dumps(line, separators=(",", ":")) + "\n")
                        n += 1
    print(f"wrote {n} synthetic windows to {path}")


if __name__ == "__main__":
    main()
