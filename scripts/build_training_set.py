"""Turn capture NDJSON into the training set the Colab notebook reads.

Run from backend/:  PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture [--out data/training]

Writes to --out:
  windows.csv       one row per kept window: ids, label, binary target y, the current rules' verdict, features
  windows_ssl.npz   X (N, 3, 300) float32: the same windows resampled to 30 Hz x 10 s for ssl-wearables, + window_id
  manifest.json     counts of everything dropped and why, label counts, feature version, input file hashes

Labels come from labels.ndjson by each window's recording time when available (a window during which the label
changed is dropped), else from the label stored at arrival. tremor_mimic and postural_bottle are the
tremor class (y=1); unsure and none are dropped;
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

from app.sense.features import FEATURE_NAMES, FEATURE_VERSION, SSL_HZ, SSL_SECONDS, extract, ssl_input
from app.sense.score import QUALITY_REASONS, score_window

# ssl-wearables was pre-trained on raw wrist acceleration with gravity included (~1 g). PADS lines from
# import_pads.py already carry gravity rebuilt from the gyroscope. Lines still marked "gravity_removed" (another
# gravity-free source without a gyroscope) get a constant 1 g for the ssl input, in the direction Kineon's watch
# measures at rest, and their gravity-angle feature is left missing.
from app.sense.gravity import RESTING_GRAVITY  # noqa: E402

TREMOR_LABELS = {"tremor_mimic", "postural_bottle", "tremor_observed", "tremor_pads_weak"}  # observed: real tremor from answered alerts; pads_weak: import_pads.py --weak-tremor
DROPPED_LABELS = {"none", "unsure"}
LABELS_FILE = "labels.ndjson"  # label changes with their times, written by app/capture.py


def _time(iso: str) -> datetime:
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def load_label_changes(capture_dir: Path) -> dict[str, list[tuple[datetime, dict]]]:
    """Label changes per stream, oldest first."""
    path = capture_dir / LABELS_FILE
    changes: dict[str, list[tuple[datetime, dict]]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                c = json.loads(line)
                changes.setdefault(c["stream"], []).append((_time(c["set_at"]), c))
            except (ValueError, KeyError, TypeError):
                continue
    for v in changes.values():
        v.sort(key=lambda x: x[0])
    return changes


def label_by_time(changes: list[tuple[datetime, dict]], start: datetime, seconds: float) -> dict | None:
    """The label in force for the whole window, or None if none was set before it or it changed during it."""
    end = start.timestamp() + seconds
    before = [c for t, c in changes if t <= start]
    changed_during = any(start < t and t.timestamp() < end for t, _ in changes)
    return before[-1] if before and not changed_during else None


def build(capture_dir: Path, out_dir: Path) -> dict:
    files = sorted(p for p in capture_dir.glob("*.ndjson") if p.name != LABELS_FILE)
    if not files:
        sys.exit(f"no .ndjson files in {capture_dir}")
    counts, dropped, labels = Counter(), Counter(), Counter()
    seen, rows, ssl_x, ssl_ids = set(), [], [], []
    changes = load_label_changes(capture_dir)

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
            detail = w.get("detail")
            stream = w.get("stream")
            if stream in changes:  # label by when the window was recorded, not when it arrived
                try:
                    by_time = label_by_time(changes[stream], _time(w["started_at"]), len(accel) / fs)
                except (ValueError, KeyError, TypeError):
                    by_time = None
                if by_time is None:
                    dropped["label_unknown_or_changed_during_window"] += 1
                    continue
                if by_time["label"] != label:
                    counts["relabelled_by_record_time"] += 1
                label, detail = by_time["label"], by_time.get("detail")
                w["participant"], w["session"] = by_time["participant"], by_time["session"]
                for k in ("variant", "wrist", "dominant_hand", "strap"):
                    w[k] = by_time.get(k)
            if label in DROPPED_LABELS:
                dropped[f"label_{label}"] += 1
                continue
            if detail and label in TREMOR_LABELS:  # a look-alike is never tremor; the API refuses this, files might not
                dropped["look_alike_detail_on_tremor_label"] += 1
                continue

            rules = score_window(accel, fs)
            if rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS:
                dropped[f"quality_{rules.reason}"] += 1
                continue

            window_id = f"{path.stem}:{n}"
            gyro = np.asarray(w["gyro"], dtype=float) if w.get("gyro") else None
            feats = extract(accel, fs, gyro)
            if w.get("gravity_removed"):  # e.g. PADS: no gravity in the signal, so this feature means nothing
                feats["gravity_angle_drift_deg"] = float("nan")
            labels[label] += 1
            rows.append({
                "window_id": window_id, "participant": w.get("participant", "unassigned"),
                "session": w.get("session", "unassigned"), "label": label, "detail": detail or "",
                "y": int(label in TREMOR_LABELS),
                "variant": w.get("variant") or "", "wrist": w.get("wrist") or "",
                "dominant_hand": "" if w.get("dominant_hand") is None else str(bool(w["dominant_hand"])).lower(),
                "strap": w.get("strap") or "",
                "dataset": w.get("dataset", "team"),
                "source": w.get("source"), "started_at": w.get("started_at"), "sample_rate_hz": fs,
                "seconds": round(len(accel) / fs, 2), "synthetic": bool(w.get("synthetic", False)),
                "rules_status": rules.status, "rules_reason": rules.reason or "",
                "rules_score": rules.tremor_score if rules.tremor_score is not None else "",
                **feats,
            })
            x = ssl_input(accel + RESTING_GRAVITY / np.linalg.norm(RESTING_GRAVITY) if w.get("gravity_removed")
                          else accel, fs)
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
    look_alikes = Counter(f"{r['label']}:{r['detail']}" for r in rows if r["detail"])
    rates = np.array([r["sample_rate_hz"] for r in rows])
    manifest = {
        "built_at": datetime.now(UTC).isoformat(),
        "feature_version": FEATURE_VERSION, "feature_names": FEATURE_NAMES,
        "ssl_input": {"sample_rate_hz": SSL_HZ, "seconds": SSL_SECONDS, "units": "g, gravity included"},
        "lines_read": counts["lines"], "windows_kept": len(rows), "ssl_windows": len(ssl_x),
        "relabelled_by_record_time": counts["relabelled_by_record_time"],
        "dropped": dict(sorted(dropped.items())), "labels": dict(sorted(labels.items())),
        "tremor_windows": sum(r["y"] for r in rows), "participants": dict(sorted(participants.items())),
        "synthetic_windows": sum(r["synthetic"] for r in rows),
        "look_alikes": dict(sorted(look_alikes.items())),
        "datasets": dict(sorted(Counter(r["dataset"] for r in rows).items())),
        # The watch measures its real rate from timestamps; a rate well under 50 Hz means CoreMotion fell behind.
        "sample_rate_hz": {"min": round(float(rates.min()), 2), "median": round(float(np.median(rates)), 2),
                           "max": round(float(rates.max()), 2), "under_45hz": int((rates < 45).sum())},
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
    if m["look_alikes"]:
        print("look-alikes (all counted as not tremor):", m["look_alikes"])
    sr = m["sample_rate_hz"]
    print(f"sample rate: median {sr['median']} Hz, min {sr['min']} Hz, {sr['under_45hz']} windows under 45 Hz")
    if m["synthetic_windows"]:
        print(f"WARNING: {m['synthetic_windows']} synthetic windows. Results on them only show the code runs.")
    print(f"wrote {args.out}/windows.csv, windows_ssl.npz, manifest.json")


if __name__ == "__main__":
    main()
