"""Export stored raw windows for analysis or model training.

Writes two files to the output folder:
  windows.csv      one row per 10-second window: id, patient, start time (UTC), source, sample rate,
                   sample count, heart rate, and the score the server gave it (or the refusal reason)
  samples.csv.gz   one row per accelerometer sample: window id, sample index, seconds from window start,
                   x, y, z in g (gravity included, as the device recorded it)

Usage (from backend/):
  PYTHONPATH=. uv run python ../scripts/export_windows.py --out ../exports
  PYTHONPATH=. uv run python ../scripts/export_windows.py --patient aniket --since 2026-11-30 --out ../exports

The data is patient health data: keep exports off shared drives and out of git.
"""
import argparse
import csv
import gzip
import os
from datetime import UTC, datetime
from pathlib import Path

from app.store.db import Store

WINDOW_COLUMNS = ["window_id", "patient_id", "started_at", "source", "sample_rate_hz", "n_samples", "heart_rate_bpm",
                  "status", "reason", "activity", "tremor_score", "band_low", "band_high", "dominant_hz"]


def export(store: Store, out: Path, patient: str | None = None, since: datetime | None = None) -> tuple[int, int]:
    """Writes the two files and returns (windows, samples) written."""
    out.mkdir(parents=True, exist_ok=True)
    rows = store.raw_windows(patient, since)
    samples = 0
    with open(out / "windows.csv", "w", newline="") as wf, gzip.open(out / "samples.csv.gz", "wt", newline="") as sf:
        w = csv.writer(wf)
        s = csv.writer(sf)
        w.writerow(WINDOW_COLUMNS)
        s.writerow(["window_id", "i", "t_s", "x_g", "y_g", "z_g"])
        for r in rows:
            w.writerow([r["id"], r["patient_id"], r["at"], r["source"], r["sample_rate_hz"], r["n"], r["heart_rate_bpm"],
                        r["status"], r["reason"], r["activity"], r["tremor_score"], r["band_low"], r["band_high"],
                        r["dominant_hz"]])
            rate = r["sample_rate_hz"]
            for i, (x, y, z) in enumerate(r["accel"]):
                s.writerow([r["id"], i, f"{i / rate:.4f}", f"{x:.5f}", f"{y:.5f}", f"{z:.5f}"])
            samples += len(r["accel"])
    return len(rows), samples


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=os.environ.get("KINEON_DB", "kineon.sqlite3"))
    ap.add_argument("--patient", help="only this patient ID")
    ap.add_argument("--since", help="only windows from this date or time (ISO, UTC if no zone)")
    ap.add_argument("--out", required=True, help="folder to write windows.csv and samples.csv.gz")
    a = ap.parse_args()
    since = datetime.fromisoformat(a.since) if a.since else None
    if since and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    n, samples = export(Store(a.db), Path(a.out), a.patient, since)
    print(f"wrote {n} windows and {samples} samples to {a.out}")


if __name__ == "__main__":
    main()
