"""Import PADS (Parkinson's Disease Smartwatch dataset, PhysioNet) as capture-format training windows.

PADS was recorded on Apple Watch Series 4 at 100 Hz, both wrists, acceleration in g and gyroscope in rad/s,
during 11 neurological exam tasks, from 469 people. Its labels are per person (condition), not per window, so:

- healthy controls' windows are imported as NOT TREMOR, the largest source of real Apple Watch negatives;
- Parkinson's and other-disorder windows are skipped by default: nobody marked which of their windows contain
  tremor, and guessing would teach the model the guess.
- With --weak-tremor, Parkinson's and essential-tremor windows from the rest and arms-out tasks are imported as
  "tremor_pads_weak" only when the rules give them a clear tremor score (>= WEAK_TREMOR_SCORE); the rest are skipped.
  These are weak labels chosen by the rules: real patient tremor waveforms, but not clinician-marked windows, so
  never compare the model with the rules on them (see docs/pads-evaluation.md).
Each recording loses its first 0.5 s (the watch vibrated to mark the start; PADS recommends cutting it). PADS
acceleration is Apple's user acceleration (gravity removed; |mean| ~0.01 g against ~1 g on Kineon's watch), so
gravity is rebuilt from the gyroscope (app.sense.gravity.with_gravity) at 100 Hz: it turns with the wrist, as a raw
accelerometer would see it. Then windows are decimated to 50 Hz, the watch's rate. Lines are marked
"gravity_reconstructed". Why rotating and not a constant 1 g: docs/pads-evaluation.md (gravity section).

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

import sys

import numpy as np
from scipy.signal import decimate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.sense.gravity import with_gravity  # noqa: E402

FS = 100.0
OUT_HZ = 50.0          # the watch's rate; see docs/pads-evaluation.md (alignment check)
TRIM_START = 50        # samples (0.5 s) of start vibration to drop, as PADS recommends
# shortcut: rules score at which every PADS healthy task has at most 5% false tremor, with rebuilt gravity
# (docs/pads-evaluation.md). Re-derive if the rules or the conversion change.
WEAK_TREMOR_SCORE = 34.0
WEAK_TREMOR_TASKS = {"Relaxed", "RelaxedTask", "StretchHold", "HoldWeight"}  # rest and postural tasks
WEAK_TREMOR_CONDITIONS = {"Parkinson's", "Essential Tremor"}
WINDOW = 1024  # PADS files are 1024 samples (10.24 s); some tasks have 2048
TASK_LABELS = {  # PADS task -> (Kineon label, look-alike-style detail for per-task reporting)
    # PADS v1.0.0 file names (Relaxed, RelaxedTask, Entrainment...) and the numbered forms some copies use.
    "Relaxed": ("rest", "pads_relaxed"), "Relaxed1": ("rest", "pads_relaxed"), "Relaxed2": ("rest", "pads_relaxed"),
    "RelaxedTask": ("rest", "pads_relaxed_task"), "RelaxedTask1": ("rest", "pads_relaxed_task"),
    "RelaxedTask2": ("rest", "pads_relaxed_task"),
    "StretchHold": ("other", "pads_stretch_hold"), "HoldWeight": ("other", "pads_hold_weight"),
    "DrinkGlas": ("other", "pads_drink_glass"), "CrossArms": ("other", "pads_cross_arms"),
    "TouchNose": ("other", "pads_touch_nose"), "Entrainment": ("other", "pads_entrainment"),
    "Entrainment1": ("other", "pads_entrainment"), "Entrainment2": ("other", "pads_entrainment"),
    "LiftHold": ("other", "pads_lift_hold"), "PointFinger": ("other", "pads_point_finger"),
    "TouchIndex": ("other", "pads_touch_index"),
}
HEALTHY = "Healthy"
LICENCE = "PADS v1.0.0, CC BY-NC-SA 4.0 (non-commercial)"


def patients(root: Path) -> dict[str, dict]:
    out = {}
    for f in sorted((root / "patients").glob("patient_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[str(d["id"])] = d
    return out


def _base_task(task: str) -> str:
    return task.rstrip("0123456789")


def convert(root: Path, out_dir: Path, tasks: list[str] | None = None, limit: int | None = None,
            weak_tremor: bool = False, rate: float = OUT_HZ) -> dict:
    from app.sense.score import score_window  # backend on PYTHONPATH; only needed for --weak-tremor
    people = patients(root)
    healthy = [pid for pid, d in people.items() if d.get("condition") == HEALTHY]
    if limit:
        healthy = healthy[:limit]
    chosen = list(healthy)
    if weak_tremor:
        chosen += [pid for pid, d in people.items() if d.get("condition") in WEAK_TREMOR_CONDITIONS]
    step = int(round(FS / rate))
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "pads_healthy.ndjson"
    base = datetime(2024, 1, 1, tzinfo=UTC)
    counts = {"people": len(healthy), "windows": 0, "files": 0, "skipped_not_healthy": len(people) - len(chosen),
              "weak_tremor_windows": 0, "weak_tremor_skipped": 0}
    n = 0
    with out.open("w", encoding="utf-8") as f:
        for pid in chosen:
            patient = people[pid].get("condition") != HEALTHY
            hand = str(people[pid].get("handedness", "")).lower()
            for task, (label, detail) in TASK_LABELS.items():
                if tasks and task not in tasks:
                    continue
                if patient and _base_task(task) not in WEAK_TREMOR_TASKS:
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
                    parts = len(x) // WINDOW
                    if parts == 0:
                        continue
                    x = x[TRIM_START:]
                    for k, seg in enumerate(np.array_split(x, parts)):  # 10.24 s files: one 9.74 s window; 20.48 s: two of ~9.99 s
                        gyr = seg[:, 4:7]
                        acc = with_gravity(seg[:, 1:4], gyr, FS)
                        if step > 1:
                            acc = decimate(acc, step, axis=0, zero_phase=True)
                            gyr = decimate(gyr, step, axis=0, zero_phase=True)
                        win_label, win_detail = label, detail
                        if patient:
                            r = score_window(acc, FS / step)
                            if r.status != "ok" or (r.tremor_score or 0) < WEAK_TREMOR_SCORE:
                                counts["weak_tremor_skipped"] += 1
                                continue
                            win_label, win_detail = "tremor_pads_weak", None
                            counts["weak_tremor_windows"] += 1
                        line = {
                            "capture_version": 2, "dataset": "pads", "licence": LICENCE, "synthetic": False,
                            "gravity_reconstructed": True,
                            "condition": people[pid].get("condition"),
                            "participant": f"pads{int(pid):03d}" if pid.isdigit() else f"pads_{pid}",
                            "session": task.lower(), "label": win_label, "detail": win_detail,
                            "wrist": side, "dominant_hand": (hand == side) if hand in ("left", "right") else None,
                            "strap": None, "variant": None, "route": "import", "source": "watch",
                            "upload_id": f"pads-{pid}-{task}-{wrist}-{k}",
                            "started_at": (base + timedelta(seconds=11 * n)).isoformat(),
                            "sample_rate_hz": FS / step,
                            "accel": np.round(acc, 6).tolist(), "gyro": np.round(gyr, 6).tolist(),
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
    ap.add_argument("--weak-tremor", action="store_true",
                    help="also import Parkinson's/essential-tremor rest and arms-out windows the rules score as clear tremor")
    ap.add_argument("--rate", type=float, default=OUT_HZ, help="output sample rate (default 50 Hz; 100 keeps PADS as is)")
    args = ap.parse_args()
    if not (args.pads_root / "patients").is_dir() or not (args.pads_root / "movement" / "timeseries").is_dir():
        raise SystemExit(f"{args.pads_root} must contain patients/ and movement/timeseries/")
    c = convert(args.pads_root, args.out, args.tasks, args.limit, args.weak_tremor, args.rate)
    print(f"imported {c['windows']} windows ({c['files']} files) from {c['people']} healthy people"
          + (f" and weak tremor: {c['weak_tremor_windows']} patient windows kept, {c['weak_tremor_skipped']} skipped"
             if args.weak_tremor else "") + f"; skipped {c['skipped_not_healthy']} other people")
    print(f"wrote {args.out / 'pads_healthy.ndjson'}  - licence: {LICENCE}")


if __name__ == "__main__":
    main()
