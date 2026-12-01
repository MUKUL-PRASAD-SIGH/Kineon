"""Import PADS (Parkinson's Disease Smartwatch dataset, PhysioNet) as capture-format training windows.

PADS was recorded on Apple Watch Series 4 at 100 Hz, both wrists, acceleration in g and gyroscope in rad/s,
during 11 neurological exam tasks, from 469 people. Its labels are per person (condition), not per window, so:

- healthy controls' windows are imported as NOT TREMOR, the largest source of real Apple Watch negatives;
- Parkinson's and other-disorder windows are skipped: nobody marked which of their windows contain tremor,
  and guessing would teach the model the guess.

Output is capture-format NDJSON (one line per 10.24 s window) tagged "dataset": "pads", so the normal builder
turns it into training rows next to the team's recordings:

  cd backend
  PYTHONPATH=. uv run python ../scripts/import_pads.py data/pads/<extracted folder> --out data/capture_public
  PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_public --out data/training_public
  # or combine: copy both folders' .ndjson files (not labels.ndjson) into one folder and build that

Licence: PADS is CC BY-NC-SA 4.0. Non-commercial use only; anything trained on it inherits that, and the
dataset and its paper must be cited (see docs/public-datasets.md).
"""
import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

FS = 100.0
WINDOW = 1024  # PADS files are 1024 samples (10.24 s); some tasks have 2048
TASK_LABELS = {  # PADS task -> (Kineon label, look-alike-style detail for per-task reporting)
    "Relaxed1": ("rest", "pads_relaxed"), "Relaxed2": ("rest", "pads_relaxed"),
    "RelaxedTask1": ("rest", "pads_relaxed_task"), "RelaxedTask2": ("rest", "pads_relaxed_task"),
    "StretchHold": ("other", "pads_stretch_hold"), "HoldWeight": ("other", "pads_hold_weight"),
    "DrinkGlas": ("other", "pads_drink_glass"), "CrossArms": ("other", "pads_cross_arms"),
    "TouchNose": ("other", "pads_touch_nose"), "Entrainment1": ("other", "pads_entrainment"),
    "Entrainment2": ("other", "pads_entrainment"),
}
HEALTHY = "Healthy"
LICENCE = "PADS v1.0.0, CC BY-NC-SA 4.0 (non-commercial)"


def patients(root: Path) -> dict[str, dict]:
    out = {}
    for f in sorted((root / "patients").glob("patient_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[str(d["id"])] = d
    return out


def convert(root: Path, out_dir: Path, tasks: list[str] | None = None, limit: int | None = None) -> dict:
    people = patients(root)
    healthy = [pid for pid, d in people.items() if d.get("condition") == HEALTHY]
    if limit:
        healthy = healthy[:limit]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "pads_healthy.ndjson"
    base = datetime(2024, 1, 1, tzinfo=UTC)
    counts = {"people": len(healthy), "windows": 0, "files": 0, "skipped_not_healthy": len(people) - len(healthy)}
    n = 0
    with out.open("w", encoding="utf-8") as f:
        for pid in healthy:
            hand = str(people[pid].get("handedness", "")).lower()
            for task, (label, detail) in TASK_LABELS.items():
                if tasks and task not in tasks:
                    continue
                for wrist in ("LeftWrist", "RightWrist"):
                    path = root / "movement" / "timeseries" / f"{pid}_{task}_{wrist}.txt"
                    if not path.exists():
                        continue
                    x = np.loadtxt(path, delimiter=",")
                    if x.ndim != 2 or x.shape[1] < 7:
                        continue
                    counts["files"] += 1
                    side = "left" if wrist == "LeftWrist" else "right"
                    for k in range(len(x) // WINDOW):
                        seg = x[k * WINDOW:(k + 1) * WINDOW]
                        line = {
                            "capture_version": 2, "dataset": "pads", "licence": LICENCE, "synthetic": False,
                            "participant": f"pads{int(pid):03d}" if pid.isdigit() else f"pads_{pid}",
                            "session": task.lower(), "label": label, "detail": detail,
                            "wrist": side, "dominant_hand": (hand == side) if hand in ("left", "right") else None,
                            "strap": None, "variant": None, "route": "import", "source": "watch",
                            "upload_id": f"pads-{pid}-{task}-{wrist}-{k}",
                            "started_at": (base + timedelta(seconds=11 * n)).isoformat(),
                            "sample_rate_hz": FS,
                            "accel": np.round(seg[:, 1:4], 6).tolist(), "gyro": np.round(seg[:, 4:7], 6).tolist(),
                        }
                        f.write(json.dumps(line, separators=(",", ":")) + "\n")
                        n += 1
    counts["windows"] = n
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pads_root", type=Path, help="folder that holds patients/ and movement/timeseries/")
    ap.add_argument("--out", type=Path, default=Path("data/capture_public"))
    ap.add_argument("--tasks", nargs="*", help="only these PADS tasks (default: all 11)")
    ap.add_argument("--limit", type=int, help="only the first N healthy people (for a quick test)")
    args = ap.parse_args()
    if not (args.pads_root / "patients").is_dir() or not (args.pads_root / "movement" / "timeseries").is_dir():
        raise SystemExit(f"{args.pads_root} must contain patients/ and movement/timeseries/")
    c = convert(args.pads_root, args.out, args.tasks, args.limit)
    print(f"imported {c['windows']} windows from {c['people']} healthy people ({c['files']} files); "
          f"skipped {c['skipped_not_healthy']} people with a diagnosis (no per-window tremor labels)")
    print(f"wrote {args.out / 'pads_healthy.ndjson'}  - licence: {LICENCE}")


if __name__ == "__main__":
    main()
