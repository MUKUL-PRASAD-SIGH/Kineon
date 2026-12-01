"""Test the rules and a trained model on real patients from PADS, the way watch windows arrive in the backend.

Run from backend/:
  PYTHONPATH=. uv run python ../scripts/eval_pads_model.py data/pads [--model data/models/<file>.onnx] [--out data/pads_eval]

PADS (PhysioNet, CC BY-NC-SA 4.0): Apple Watch Series 4 on both wrists, 100 Hz, acceleration (g) and rotation
(rad/s), 11 seated tasks of 10-20 s, diagnosis per person. There are no per-window tremor labels, so this is not an
accuracy test. It measures two things that are valid without them:
  1. False tremor on healthy controls: they have no pathological tremor, so any "tremor" answer is a false alarm.
  2. Tremor answers by diagnosis and task: Parkinson's and essential tremor at rest or holding the arms out should be
     clearly higher than healthy people. Not every patient trembles in every task, so this is a direction check.
Each recording is low-pass filtered and decimated to 50 Hz (the watch rate) and cut into 10 s windows (a final
part of at least 5 s is kept), then scored with app.sense.score and the model gate exactly as /v1/windows does.
PADS acceleration has gravity removed (Apple's user acceleration, |mean| ~0.01 g) while Kineon's watch sends gravity
included. As in import_pads.py, the first 0.5 s (start vibration) is dropped and gravity is rebuilt from the gyroscope
at 100 Hz (app.sense.gravity), so it turns with the wrist as a raw accelerometer would see it; then decimated.
Writes a per-window CSV to --out (outside Git: patient data under a licence). Cite: Varghese et al., npj Parkinson's
Disease 2024; PADS v1.0.0, doi:10.13026/m0w9-zx22.
"""
import argparse
import collections
import csv
import glob
import json
import os
from pathlib import Path

import numpy as np
from scipy.signal import decimate

from app.sense.gravity import with_gravity
from app.sense.model_gate import load_gate
from app.sense.score import QUALITY_REASONS, score_window

PADS_HZ, WATCH_HZ = 100.0, 50.0
WINDOW_S, MIN_S = 10.0, 5.0


def group(condition: str) -> str:
    c = condition.lower()
    if "parkinson" in c and "atypical" not in c:
        return "Parkinson's"
    if "essential" in c:
        return "Essential tremor"
    if "healthy" in c:
        return "Healthy"
    return "Other movement disorder"


def windows(x: np.ndarray):
    """(accel, gyro) at 50 Hz, ~10 s each, after the 0.5 s start trim, with gravity rebuilt from the gyroscope."""
    parts = max(1, len(x) // 1024)
    for seg in np.array_split(x[50:], parts):
        if len(seg) < MIN_S * PADS_HZ:
            continue
        acc = decimate(with_gravity(seg[:, 1:4], seg[:, 4:7], PADS_HZ), 2, axis=0, zero_phase=True)
        gyr = decimate(seg[:, 4:7], 2, axis=0, zero_phase=True)
        yield acc, gyr


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pads_dir", type=Path)
    ap.add_argument("--model", help="a .onnx model with its .meta.json next to it")
    ap.add_argument("--out", type=Path, default=Path("data/pads_eval"))
    a = ap.parse_args()

    gate, err = load_gate(a.model)
    if a.model and gate is None:
        raise SystemExit(f"model not loaded: {err}")
    people = {}
    for f in glob.glob(str(a.pads_dir / "patients" / "patient_*.json")):
        d = json.load(open(f))
        people[d["id"]] = group(d.get("condition", ""))

    a.out.mkdir(parents=True, exist_ok=True)
    out_csv = a.out / ("windows-" + (gate.version if gate else "rules") + ".csv")
    counts = collections.defaultdict(collections.Counter)
    with open(out_csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subject", "group", "task", "wrist", "window", "rules_status", "rules_reason", "rules_score",
                    "rules_hz", "model_p", "decision"])
        for path in sorted(glob.glob(str(a.pads_dir / "movement" / "timeseries" / "*.txt"))):
            sid, task, wrist = Path(path).stem.split("_", 2)
            if sid not in people:
                continue
            x = np.loadtxt(path, delimiter=",")
            for i, (acc, gyr) in enumerate(windows(x)):
                rules = score_window(acc, WATCH_HZ)
                if rules.status != "ok" and rules.reason in QUALITY_REASONS:
                    decision, p = "quality", None
                elif gate is None:
                    decision, p = ("tremor" if rules.status == "ok" else "not_tremor"), None
                else:
                    p = gate.probability(acc, WATCH_HZ, gyr)
                    decision = ("tremor" if p >= gate.tremor_at_or_above
                                else "not_tremor" if p <= gate.not_tremor_at_or_below else "unsure")
                g = people[sid]
                counts[(g, task)][decision] += 1
                counts[(g, "ALL")][decision] += 1
                w.writerow([sid, g, task, wrist, i, rules.status, rules.reason, rules.tremor_score, rules.dominant_hz,
                            None if p is None else round(float(p), 4), decision])

    name = gate.version if gate else "rules only (a scored window counts as tremor)"
    print(f"Detector: {name}\nPer-window CSV: {out_csv}\n")
    groups = ["Healthy", "Parkinson's", "Essential tremor", "Other movement disorder"]
    tasks = sorted({t for (_, t) in counts if t != "ALL"}) + ["ALL"]
    print(f"{'task':14}" + "".join(f"{g[:16]:>20}" for g in groups))
    for t in tasks:
        cells = []
        for g in groups:
            c = counts.get((g, t), collections.Counter())
            judged = sum(v for k, v in c.items() if k != "quality")
            cells.append(f"{100 * c['tremor'] / judged:5.1f}% of {judged:<5}" if judged else f"{'-':>12}")
        print(f"{t:14}" + "".join(f"{x:>20}" for x in cells))
    print("\nCells: share of windows answered 'tremor', of windows that passed the quality gate.")
    hc = counts[("Healthy", "ALL")]
    judged = sum(v for k, v in hc.items() if k != "quality")
    print(f"Healthy controls, all tasks: {hc['tremor']} false tremor of {judged} windows "
          f"({100 * hc['tremor'] / max(judged, 1):.1f}%); unsure {hc['unsure']}; quality refusals {hc['quality']}")


if __name__ == "__main__":
    main()
