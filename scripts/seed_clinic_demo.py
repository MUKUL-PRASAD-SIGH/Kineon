"""Fill a running backend with an illustrative patient for the clinic dashboard (dashboard /clinic), and optionally
keep sending live readings so the page can be shown updating.

Run from backend/ against a demo backend (never one with real patients):
  PYTHONPATH=. uv run python ../scripts/seed_clinic_demo.py --url http://localhost:8000 --db data/demo.db
  PYTHONPATH=. uv run python ../scripts/seed_clinic_demo.py --url http://localhost:8000 --db data/demo.db --live
  PYTHONPATH=. uv run python ../scripts/seed_clinic_demo.py --url http://localhost:8000 --db data/demo.db --emergency

Run it with the same KINEON_MODEL as the backend so history is scored by the same model. Everything is synthetic: rest, brushing and walking windows, and a Parkinson's-like 5 Hz rest tremor that rises as
each dose (8:00, 14:00, 20:00) wears off. The patient is marked illustrative in the database (--db, the backend's
KINEON_DB), so every screen says so. It prints the doctor's sign-in for /clinic.
"""
import argparse
import math
import os
import time
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np

from app.store.db import Store
from tests.synth import brushing, walking, window

FS = 50
PASSWORD = "kineon-demo"


def parkinson_like(rng, amp):
    """About 5 Hz, steady, with matching rotation: the shape of the PADS tremor windows (TremorKit parkinsonLike)."""
    t = np.arange(10 * FS) / FS
    phase = 2 * np.pi * np.cumsum(5.0 + 0.05 * np.sin(2 * np.pi * 0.1 * t + rng.uniform(0, 6))) / FS
    s = amp * (1 + 0.15 * np.sin(2 * np.pi * 0.3 * t + rng.uniform(0, 6))) * np.sin(phase)
    a = rng.normal(0, 0.006, (len(t), 3))
    a[:, 2] += 1.0
    a += s[:, None] * np.array([0.8, 0.5, 0.3])
    g = rng.normal(0, 0.02, (len(t), 3)) + (4.6 * s)[:, None] * np.array([0.3, 0.9, 0.3])
    return a, g


def rotation(rng, a):
    """A plausible gyroscope trace for an accel-only synthetic window."""
    d = a - a.mean(axis=0)
    return 3 * d @ np.array([[0.2, 0.9, 0.1], [0.7, 0.1, 0.4], [0.1, 0.3, 0.8]]) + rng.normal(0, 0.02, a.shape)


def tremor_chance(local: datetime, wears_off_h: float) -> float:
    """Low just after a dose, rising as it wears off (doses at 8, 14 and 20 h)."""
    hours = local.hour + local.minute / 60
    since = min((hours - d) % 24 for d in (8, 14, 20))
    return 0.05 + 0.45 / (1 + math.exp(-(since - wears_off_h) * 2))


def reading(rng, local: datetime, wears_off_h: float = 3.5):
    """One 10 s window: (accel, gyro)."""
    u = rng.uniform()
    if u < tremor_chance(local, wears_off_h):
        return parkinson_like(rng, amp=rng.uniform(0.08, 0.2))
    if u < 0.62:
        a = window(noise=0.004, seed=int(rng.integers(1 << 30)))
    elif u < 0.72:
        a = brushing(seed=int(rng.integers(1 << 30)))
    else:
        a = walking(seed=int(rng.integers(1 << 30)))
    return a, rotation(rng, a)


def account(c: httpx.Client, email: str, role: str, **extra) -> str:
    r = c.post("/v2/auth/register", json={"email": email, "password": PASSWORD, "role": role, **extra})
    if r.status_code in (400, 403, 409):  # exists already (an illustrative patient refuses a new account: 403)
        r = c.post("/v2/auth/login", json={"email": email, "password": PASSWORD})
    r.raise_for_status()
    return r.json()["token"]


def scorer(db: str):
    """History goes straight into the demo database through the backend's own scorer and model (much faster than
    one HTTP request per reading, and a backlog must not raise alerts anyway). Live readings still use HTTP."""
    os.environ["KINEON_DB"] = db
    import app.main as main  # noqa: PLC0415 - reads KINEON_DB (and KINEON_MODEL) when imported
    from app.schemas import MotionWindow  # noqa: PLC0415

    def store(pid: str, at: datetime, a, g):
        w = MotionWindow(patient_id=pid, started_at=at, sample_rate_hz=FS, accel=np.asarray(a).tolist(),
                         gyro=np.asarray(g).tolist(), source="watch")
        main.store.add_score(pid, at, main._score(w), raw=w)
    return store


def post(c: httpx.Client, pid: str, at: datetime, a, g):
    c.post("/v1/windows", json={"patient_id": pid, "started_at": at.isoformat(), "sample_rate_hz": FS,
                                 "accel": np.asarray(a).tolist(), "gyro": np.asarray(g).tolist(), "source": "watch"}).raise_for_status()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--db", required=True, help="the backend's KINEON_DB, to mark the patient illustrative")
    ap.add_argument("--patient", default="demo-clinic")
    ap.add_argument("--days", type=int, default=21)
    ap.add_argument("--every", type=int, default=60, help="seconds between seeded readings (the watch sends every 10)")
    ap.add_argument("--change-days-ago", type=int, default=10,
                    help="a dose increase this many days ago, after which tremor sets in later after each dose (0: none)")
    ap.add_argument("--live", action="store_true", help="after seeding, send a reading every 10 s until Ctrl-C")
    ap.add_argument("--emergency", action="store_true",
                    help="only send a minute of tremor clearly above this patient's usual, now: opens an emergency")
    args = ap.parse_args()
    rng = np.random.default_rng(7)
    c = httpx.Client(base_url=args.url, timeout=60)
    pid = args.patient

    if args.emergency:
        for k in range(5):
            a, g = parkinson_like(rng, amp=0.4)
            post(c, pid, datetime.now(UTC) - timedelta(seconds=50 - 10 * k), a, g)
        print(f"Sent a minute of strong tremor for {pid}: an emergency should be open now.")
        return

    patient = account(c, f"{pid}@example.invalid", "patient", patient_id=pid)
    Store(args.db).add_patient(pid, illustrative=True)
    doctor = account(c, f"doctor-{pid}@example.invalid", "doctor", display_name="Dr Demo, Kineon Clinic")
    code = c.post(f"/v2/patients/{pid}/doctor-invites", json={"access_days": 90, "share_record": False},
                  headers={"Authorization": f"Bearer {patient}"}).json()["code"]
    c.post("/v2/doctor/links", json={"code": code}, headers={"Authorization": f"Bearer {doctor}"})
    seeded = c.get(f"/v2/doctor/patients/{pid}/readings", params={"limit": 1}, headers={"Authorization": f"Bearer {doctor}"}).json()

    store = scorer(args.db) if not seeded else None
    now = datetime.now().astimezone()
    change = (now - timedelta(days=args.change_days_ago)).date() if args.change_days_ago else None
    start = (now - timedelta(days=args.days)).replace(hour=0, minute=0, second=0, microsecond=0)
    n = 0
    day = start
    while day.date() <= now.date() and not seeded:
        after = change is not None and day.date() >= change
        label, wears_off = ("Levodopa 150 mg", 5.0) if after else ("Levodopa 100 mg", 3.5)
        for dose in (8, 14, 20):
            taken = day.replace(hour=dose, minute=int(rng.integers(0, 20)))
            if taken < now:
                c.post(f"/v1/patients/{pid}/doses", json={"taken_at": taken.astimezone(UTC).isoformat(), "label": label})
        t = day.replace(hour=8)
        end = min(day.replace(hour=21), now - timedelta(minutes=10))
        while t < end:
            a, g = reading(rng, t, wears_off)
            store(pid, t.astimezone(UTC), a, g)
            n += 1
            t += timedelta(seconds=args.every)
        day += timedelta(days=1)
    if seeded:
        print(f"{pid} already has readings: not seeding again.")
    else:
        print(f"Seeded {n} readings over {args.days} days for {pid} (illustrative)"
              + (f"; dose raised on {change:%d %b}: compare around it in Visit summary." if change else "."))
    print(f"Run the dashboard (cd dashboard && npm run dev), open http://localhost:5173/clinic, sign in as "
          f"doctor-{pid}@example.invalid / {PASSWORD}")

    if args.live:
        print("Sending a reading every 10 s. Ctrl-C to stop.")
        try:
            while True:
                at = datetime.now().astimezone()
                a, g = reading(rng, at, 5.0 if change else 3.5)
                post(c, pid, at.astimezone(UTC), a, g)
                time.sleep(10)
        except KeyboardInterrupt:
            print("Stopped.")


if __name__ == "__main__":
    main()
