"""File a person's recorded everyday movements as their personal movement baseline.

Until the apps have a calibration screen, this bridges capture mode and the calibration API: it takes one
participant's labelled windows from the capture folder (labelled by recording time, as the training-set builder
does) and posts their everyday activities to POST /v2/patients/{patient_id}/calibration.

Run from backend/:
  PYTHONPATH=. uv run python ../scripts/calibrate_from_capture.py data/capture --participant p01 \
      --patient-id <app patient id> --token <patient sign-in token> --server http://localhost:8000

Calibration needs the patient's (or a linked guardian's) sign-in token: POST /v2/auth/login returns it.

Never filed: rest (for someone with rest tremor, their "normal rest" is the tremor), the two tremor labels,
"none" and "unsure". Record the activities under normal conditions, with someone watching.
"""
import argparse
import importlib.util
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("build_training_set", HERE / "build_training_set.py")
bts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bts)

# capture label (and look-alike detail) -> calibration activity
BY_LABEL = {"brushing": "brushing", "writing": "writing", "stirring": "stirring", "walking": "walking",
            "typing": "typing", "waving": "waving", "other": "other"}
BY_DETAIL = {
    "eating_with_hand": "eating", "washing_hands": "washing", "washing_dishes": "washing",
    "washing_clothes": "washing", "chopping": "cooking", "kneading_dough": "cooking", "rolling_roti": "cooking",
    "grinding": "cooking", "electric_toothbrush": "brushing",
}
NEVER = {"rest", "tremor_mimic", "postural_bottle", "none", "unsure"}


def activity_for(label: str, detail: str | None) -> str | None:
    if label in NEVER:
        return None
    if detail and detail in BY_DETAIL:
        return BY_DETAIL[detail]
    if detail and label == "other":
        return None  # rides, devices and gestures are not a person's own movement pattern
    return BY_LABEL.get(label)


def select(capture_dir: Path, participant: str) -> list[tuple[str, dict]]:
    """(activity, window line) for one participant's everyday activities, labelled by recording time."""
    changes = bts.load_label_changes(capture_dir)
    out = []
    for path in sorted(p for p in capture_dir.glob("*.ndjson") if p.name != bts.LABELS_FILE):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                w = json.loads(line)
            except ValueError:
                continue
            label, detail, who = w.get("label"), w.get("detail"), w.get("participant")
            stream = w.get("stream")
            if stream in changes:
                c = bts.label_by_time(changes[stream], bts._time(w["started_at"]),
                                      len(w["accel"]) / float(w["sample_rate_hz"]))
                if c is None:
                    continue
                label, detail, who = c["label"], c.get("detail"), c["participant"]
            if who != participant:
                continue
            activity = activity_for(label, detail)
            if activity:
                out.append((activity, w))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture_dir", type=Path)
    ap.add_argument("--participant", required=True)
    ap.add_argument("--patient-id", required=True)
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--token", required=True, help="sign-in token of the patient or a linked guardian")
    args = ap.parse_args()
    chosen = select(args.capture_dir, args.participant)
    if not chosen:
        sys.exit(f"no everyday-activity windows for participant {args.participant}")
    sent = refused = 0
    status = None
    for activity, w in chosen:
        body = {"activity": activity, "window": {
            "patient_id": args.patient_id, "started_at": w["started_at"], "sample_rate_hz": w["sample_rate_hz"],
            "accel": w["accel"], "gyro": w.get("gyro"), "source": "watch"}}
        req = urllib.request.Request(f"{args.server}/v2/patients/{args.patient_id}/calibration",
                                     json.dumps(body).encode(), {"Content-Type": "application/json",
                                                                 "Authorization": f"Bearer {args.token}"})
        try:
            status = json.loads(urllib.request.urlopen(req).read())
            sent += 1
        except urllib.error.HTTPError as e:
            refused += 1
            print(f"refused ({activity}): {e.read().decode()[:120]}")
    print(f"filed {sent} windows, refused {refused}")
    if status:
        print("windows per activity:", status["windows"], "| ready:", status["ready"])


if __name__ == "__main__":
    main()
