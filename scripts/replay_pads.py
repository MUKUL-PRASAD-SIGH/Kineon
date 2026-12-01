"""Demo: replay a real patient's PADS recording into the backend, the way the watch sends windows.

Nobody on the team has tremor, and imitated tremor is not patient tremor. This sends real Parkinson's /
essential-tremor recordings from PADS through the same route the iPhone uses (/v1/windows, source "watch"), converted
exactly as for training (start vibration trimmed, gravity rebuilt from the gyroscope, 50 Hz), one window every
--every seconds with the current time, so the app, the Model check card and the doctor dashboard show what the model
decides. Say on stage that it is a replayed recording of a real patient from a public dataset.

Run from backend/ (backend running, PADS in data/pads):
  PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay
  PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy   # contrast first

Use a patient id of its own (not a real person's, not capture-rig): every window is saved to that id's history,
and in capture mode it would be saved as training data under that id's current label, so the script refuses to send
to an id the labeller is labelling. PADS: CC BY-NC-SA 4.0, non-commercial; cite Varghese et al., npj Parkinson's
Disease 2024; doi:10.13026/m0w9-zx22.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_pads_model import windows  # noqa: E402  same conversion as the evaluation and training

# Recordings the deployed model (xgb-fv2-20261201-1421) calls tremor in every window: Parkinson's rest tremor at
# about 4-4.5 Hz, rules score 80-100. Subject, task, wrist.
TREMOR = [("060", "Relaxed", "RightWrist"), ("060", "RelaxedTask", "RightWrist"),
          ("223", "Relaxed", "RightWrist"), ("223", "RelaxedTask", "RightWrist")]
# A healthy control at rest, for contrast (any healthy recording should read not tremor).
HEALTHY_TASKS = ("Relaxed", "RelaxedTask")


def post(server: str, body: dict) -> dict:
    req = urllib.request.Request(server.rstrip("/") + "/v1/windows", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def labelled(server: str, pid: str) -> bool:
    try:
        with urllib.request.urlopen(f"{server.rstrip('/')}/v2/capture/label?patient_id={pid}", timeout=5) as r:
            return json.load(r).get("label") not in (None, "none")
    except urllib.error.HTTPError:
        return False  # capture mode off, or no label for this id


def healthy_recordings(pads: Path, n: int):
    for f in sorted((pads / "patients").glob("patient_*.json")):
        d = json.load(open(f))
        if "healthy" in d.get("condition", "").lower():
            for task in HEALTHY_TASKS:
                p = pads / "movement" / "timeseries" / f"{d['id']}_{task}_RightWrist.txt"
                if p.exists():
                    yield d["id"], task, "RightWrist", p
                    n -= 1
                    if n == 0:
                        return


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pads_dir", type=Path)
    ap.add_argument("--patient", default="pads-replay", help="patient id to send to (its own, not a real person's)")
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--every", type=float, default=10.0, help="seconds between windows (10 = real time)")
    ap.add_argument("--with-healthy", action="store_true", help="first replay 2 healthy rest recordings")
    ap.add_argument("--repeat", type=int, default=1, help="play the tremor recordings this many times")
    a = ap.parse_args()
    if a.patient == "capture-rig" or labelled(a.server, a.patient):
        raise SystemExit(f"{a.patient} is being labelled for training; use a separate id such as pads-replay")

    plan = []
    if a.with_healthy:
        plan += [("healthy", *r) for r in healthy_recordings(a.pads_dir, 2)]
    for _ in range(a.repeat):
        plan += [("patient", s, t, w, a.pads_dir / "movement" / "timeseries" / f"{s}_{t}_{w}.txt") for s, t, w in TREMOR]

    print(f"Replaying PADS recordings to {a.patient} at {a.server}, one window every {a.every:g} s")
    for who, sid, task, wrist, path in plan:
        x = np.loadtxt(path, delimiter=",")
        for acc, gyr in windows(x):
            body = {"patient_id": a.patient, "started_at": datetime.now(UTC).isoformat(), "sample_rate_hz": 50.0,
                    "accel": acc.round(5).tolist(), "gyro": gyr.round(5).tolist(), "source": "watch"}
            r = post(a.server, body)
            shown = f"score {r['tremor_score']:.0f} at {r.get('dominant_hz') or 0:.1f} Hz" if r["status"] == "ok" \
                else f"Not enough data ({r.get('reason')})"
            print(f"  {who:8} PADS {sid} {task:12} {wrist:10} -> {shown}")
            time.sleep(a.every)
    print("Done. Cite PADS (CC BY-NC-SA 4.0) when showing this.")


if __name__ == "__main__":
    main()
