"""Turn answered alerts into training windows, automatically.

Every alert a guardian or patient answered "false positive" is a real-life example of a movement that fooled
Kineon, with its cause. This script finds the stored raw watch windows inside each answered alert and writes
them as capture-format NDJSON (dataset "alerts"), so the normal builder adds them to the training set:

  cd backend
  KINEON_DB=kineon.sqlite3 PYTHONPATH=. uv run python ../scripts/export_alert_windows.py --out data/capture_alerts
  PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_alerts --out data/training_alerts
  # or copy the .ndjson next to the team's capture files and build them together

What goes in:
- false positive -> NOT tremor, labelled from the cause (brushing, eating, a vehicle ride ...);
- confirmed tremor -> left out by default: a guardian's "it was tremor" is not a clinician's confirmation.
  --include-confirmed adds them as tremor; use it only after a clinician has reviewed those alerts;
- unsure and open alerts -> left out;
- cold or shivering -> left out: a shiver is real involuntary movement, not a look-alike.
Patient ids are replaced by a hashed code, so the files carry no app identifiers. They are still health data:
keep them out of Git, and use them only for patients who agreed to their data training the model.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

WINDOW_SLACK_S = 10  # windows that started up to one window before the alert's first tremor window
# guardian cause -> (Kineon label, look-alike detail)
CAUSES = {
    "brushing": ("brushing", None), "electric_toothbrush": ("brushing", "electric_toothbrush"),
    "eating_with_hand": ("other", "eating_with_hand"), "cooking": ("other", "cooking"),
    "washing": ("other", "washing_hands"), "writing": ("writing", None), "walking": ("walking", None),
    "vehicle": ("other", "vehicle"), "phone_or_device": ("other", "phone_vibrating"),
    "loose_watch": ("other", "loose_watch"), "other": ("other", "guardian_other"),
}
NEVER = {"cold_or_shivering"}


def participant_code(pid: str) -> str:
    return "alert" + hashlib.sha256(pid.encode()).hexdigest()[:10]


def export(store, out_dir: Path, include_confirmed: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {"alerts_used": 0, "windows": 0, "skipped_alerts": 0}
    path = out_dir / "alert_windows.ndjson"
    with path.open("w", encoding="utf-8") as f:
        for pid in store.alert_patient_ids():
            for a in store.alerts(pid):
                if a.status == "false_positive" and a.cause not in NEVER:
                    label, detail = CAUSES.get(a.cause or "other", ("other", "guardian_other"))
                elif a.status == "tremor_confirmed" and include_confirmed:
                    label, detail = "tremor_observed", None  # real tremor seen in daily life, not imitated
                else:
                    counts["skipped_alerts"] += 1
                    continue
                start = a.started_at - timedelta(seconds=WINDOW_SLACK_S)
                used = 0
                for w in store.raw_windows(pid, since=start):
                    at = datetime.fromisoformat(w["at"]) if isinstance(w["at"], str) else w["at"]
                    if at > a.ended_at or w["source"] != "watch":
                        continue
                    line = {"capture_version": 2, "dataset": "alerts", "synthetic": False,
                            "participant": participant_code(pid), "session": f"alert-{a.id}", "label": label,
                            "detail": detail, "route": "alert", "source": "watch",
                            "upload_id": f"alert-{a.id}-{w['id']}", "started_at": at.isoformat(),
                            "sample_rate_hz": w["sample_rate_hz"], "accel": w["accel"], "gyro": w["gyro"],
                            "alert_status": a.status}
                    f.write(json.dumps(line, separators=(",", ":")) + "\n")
                    used += 1
                counts["windows"] += used
                counts["alerts_used"] += bool(used)
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("data/capture_alerts"))
    ap.add_argument("--include-confirmed", action="store_true",
                    help="also export guardian-confirmed tremor (only after a clinician reviewed them)")
    args = ap.parse_args()
    from app.store.db import Store
    store = Store(os.environ.get("KINEON_DB", "kineon.sqlite3"))
    c = export(store, args.out, args.include_confirmed)
    print(f"exported {c['windows']} windows from {c['alerts_used']} answered alerts "
          f"({c['skipped_alerts']} alerts skipped: open, unsure, shivering or unconfirmed tremor)")
    print(f"wrote {args.out / 'alert_windows.ndjson'}")


if __name__ == "__main__":
    main()
