"""Turn capture NDJSON into the training set the Colab notebook reads.

Run from backend/:  PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture [--out data/training]

Writes to --out:
  windows.csv       one row per kept window: ids, label, binary target y, the current rules' verdict, features
  windows_ssl.npz   X (N, 3, 300) float32: the same windows resampled to 30 Hz x 10 s for ssl-wearables, + window_id
  manifest.json     counts of everything dropped and why, label counts, feature version, input file hashes

Labels: tremor_mimic and postural_bottle are the tremor class (y=1); unsure and none are dropped;
everything else is not tremor (y=0). Windows the quality gate refuses are dropped and counted, because the
model never sees them in the app either. The rules' voluntary_movement refusal is kept as a comparator column.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from app.sense.features import FEATURE_NAMES, FEATURE_VERSION, extract
from app.sense.score import score_window

TREMOR_LABELS = {"tremor_mimic", "postural_bottle"}
DROPPED_LABELS = {"none", "unsure"}
QUALITY_REASONS = {"malformed_data", "sample_rate_too_low", "window_too_short", "sensor_saturated",
                   "no_motion_signal", "motion_artefact_or_noise"}
SSL_HZ, SSL_SECONDS = 30, 10
SSL_MIN_SECONDS = 9.5  # shorter windows are kept for XGBoost but left out of the ssl-wearables array


def ssl_window(accel: np.ndarray, fs: float) -> np.ndarray | None:
    """First 10 s, linearly resampled to 30 Hz, as (3, 300) float32; None if the window is under 9.5 s."""
    seconds = len(accel) / fs
    if seconds < SSL_MIN_SECONDS:
        return None
    t = np.arange(len(accel)) / fs
    target = np.arange(SSL_HZ * SSL_SECONDS) / SSL_HZ * min(seconds, SSL_SECONDS) / SSL_SECONDS
    return np.stack([np.interp(target, t, accel[:, i]) for i in range(3)]).astype("f4")


def build(capture_dir: Path, out_dir: Path) -> dict:
    files = sorted(capture_dir.glob("*.ndjson"))
    if not files:
        sys.exit(f"no .ndjson files in {capture_dir}")
    counts, dropped, labels = Counter(), Counter(), Counter()
    seen, rows, ssl_x, ssl_ids = set(), [], [], []

    for path in files:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            counts["lines"] += 1
            try:
                w = json.loads(line)
                accel = np.asarray(w["accel"], dtype=float)
                fs = float(w["sample_rate_hz"])
            except (ValueError, KeyError, TypeError):
                dropped["unreadable_line"] += 1
                continue
            key = w.get("upload_id") or (w.get("participant"), w.get("started_at"), w.get("source"))
            key = json.dumps(key)
            if key in seen:  # the watch outbox retries uploads; keep the first copy
                dropped["duplicate_upload"] += 1
                continue
            seen.add(key)
            label = w.get("label", "none")
            if label in DROPPED_LABELS:
                dropped[f"label_{label}"] += 1
                continue

            rules = score_window(accel, fs)
            if rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS:
                dropped[f"quality_{rules.reason}"] += 1
                continue

            window_id = f"{path.stem}:{n}"
            gyro = np.asarray(w["gyro"], dtype=float) if w.get("gyro") else None
            feats = extract(accel, fs, gyro)
            labels[label] += 1
            rows.append({
                "window_id": window_id, "participant": w.get("participant", "unassigned"),
                "session": w.get("session", "unassigned"), "label": label, "y": int(label in TREMOR_LABELS),
                "source": w.get("source"), "started_at": w.get("started_at"), "sample_rate_hz": fs,
                "seconds": round(len(accel) / fs, 2), "synthetic": bool(w.get("synthetic", False)),
                "rules_status": rules.status, "rules_reason": rules.reason or "",
                "rules_score": rules.tremor_score if rules.tremor_score is not None else "",
                **feats,
            })
            x = ssl_window(accel, fs)
            if x is None:
                dropped["ssl_only_too_short"] += 1  # still in windows.csv
            else:
                ssl_x.append(x)
                ssl_ids.append(window_id)

    if not rows:
        sys.exit("no usable windows: every line was dropped (see counts above)")
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "windows.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    np.savez_compressed(out_dir / "windows_ssl.npz", X=np.stack(ssl_x) if ssl_x else np.zeros((0, 3, 300), "f4"),
                        window_id=np.array(ssl_ids))

    participants = Counter(r["participant"] for r in rows)
    manifest = {
        "built_at": datetime.now(UTC).isoformat(),
        "feature_version": FEATURE_VERSION, "feature_names": FEATURE_NAMES,
        "ssl_input": {"sample_rate_hz": SSL_HZ, "seconds": SSL_SECONDS, "units": "g, gravity included"},
        "lines_read": counts["lines"], "windows_kept": len(rows), "ssl_windows": len(ssl_x),
        "dropped": dict(sorted(dropped.items())), "labels": dict(sorted(labels.items())),
        "tremor_windows": sum(r["y"] for r in rows), "participants": dict(sorted(participants.items())),
        "synthetic_windows": sum(r["synthetic"] for r in rows),
        "inputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture_dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/training"))
    args = ap.parse_args()
    m = build(args.capture_dir, args.out)
    print(f"kept {m['windows_kept']} of {m['lines_read']} windows from {len(m['participants'])} participants "
          f"({m['tremor_windows']} tremor); ssl array {m['ssl_windows']}")
    print("dropped:", m["dropped"] or "nothing")
    print("labels:", m["labels"])
    if m["synthetic_windows"]:
        print(f"WARNING: {m['synthetic_windows']} synthetic windows. Results on them only show the code runs.")
    print(f"wrote {args.out}/windows.csv, windows_ssl.npz, manifest.json")


if __name__ == "__main__":
    main()
