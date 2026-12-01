"""Full-day test on COPS: days of home wear by people with Parkinson's, against their own hourly tremor diary.

COPS (OSF osf.io/5xvwn, CC BY 4.0; Scientific Data 2026, doi:10.1038/s41597-026-06999-6): a wrist accelerometer on
each wrist for about a week, in g with gravity included, 100 Hz, no gyroscope, one file per wrist per hour. Every hour
the patient rated tremor in a diary: 0 none, 1 weak, 2 strong. Never used for training, so this is a held-out test of
what Kineon does over real days: tremor minutes per hour, concerns and alerts, compared with the diary.

Each hour is read straight from the patient's zip (no unpacking: about 5 GB per patient unpacked), decimated to
50 Hz and cut into 10 s windows. Each window is scored with app.sense.score and the model gate as /v1/windows scores
a watch window, then every day runs through app.sense.history in time order (concern, alert, alerts merged within
history.ALERT_MERGE_S), the same way the backend does after each upload. Diary labels are the patient's own: weak
labels, good for "does tremor time follow the diary", not for window accuracy.

Run from backend/ (download COPS-<n>.zip from https://osf.io/5xvwn/ into data/cops/):
  PYTHONPATH=. uv run python ../scripts/eval_cops.py data/cops/COPS-4.zip --model data/models/<model>.onnx [--wrist both]
Per-hour CSV to --out (default data/cops_eval, outside Git: health data under a licence).
"""
import argparse
import collections
import csv
import io
import re
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.signal import decimate

from app.schemas import ScoreResult, TimelinePoint
from app.sense import history
from app.sense.model_gate import UNCERTAIN, load_gate
from app.sense.score import QUALITY_REASONS, score_window

COPS_HZ, FS, WIN = 100.0, 50.0, 500  # 10 s windows at 50 Hz
T0 = datetime(2026, 1, 1, tzinfo=UTC)  # COPS gives study day and clock time only
HISTORY_TAIL = 600  # history is judged on the last 600 windows (~100 min): covers every look-back and the baseline


def diary(z: zipfile.ZipFile, sid: str) -> list[dict]:
    text = z.read(f"{sid}/{sid}_symptomdiary.csv").decode("utf-8", "replace").splitlines()
    head = text[0].split(";")
    return [dict(zip(head, line.split(";"))) for line in text[1:] if line.strip()]


def affected_side(z: zipfile.ZipFile, sid: str) -> str | None:
    """'left' or 'right' from the OFF-medication UPDRS rest and postural tremor items, whichever arm scores higher."""
    try:
        rows = z.read(f"{sid}/{sid}_UPDRS_OFF.csv").decode("utf-8", "replace").splitlines()
        r = dict(zip(rows[0].split(";"), rows[1].split(";")))
        def score(side):
            vals = [r.get(f"Item3{'b' if side == 'right' else 'c'}_TremorAtRest{side.title()}Arm", "nan"),
                    r.get(f"Item4{'a' if side == 'right' else 'b'}_TremorPosturalAction{side.title()}Arm", "nan")]
            return sum(float(v) for v in vals if v not in ("", "NaN", "nan"))
        left, right = score("left"), score("right")
        return None if left == right else ("left" if left > right else "right")
    except (KeyError, IndexError, ValueError):
        return None


def hour_signal(z: zipfile.ZipFile, sid: str, name: str) -> tuple[np.ndarray, float] | None:
    """(accel at 50 Hz in g, start second of day) for one hourly file, read from the nested zip."""
    try:
        inner = zipfile.ZipFile(io.BytesIO(z.read(f"{sid}/Accelerometry/{name.replace('.csv', '.zip')}")))
        raw = inner.read(inner.namelist()[0]).decode("utf-8", "replace").splitlines()[1:]
    except KeyError:
        return None
    if len(raw) < WIN * 2:
        return None
    first = raw[0].split(";")[0]
    h, m, s = first.split(":")
    start = int(h) * 3600 + int(m) * 60 + float(s)
    xyz = np.array([[float(v) for v in line.split(";")[1:4]] for line in raw if line.count(";") >= 3], dtype=float)
    return decimate(xyz, 2, axis=0, zero_phase=True), start


def score(acc: np.ndarray, gate, lo: float, hi: float) -> ScoreResult:
    """The backend's gate.apply, with the cutoffs given (so one model file can be tested at several cutoffs)."""
    rules = score_window(acc, FS)
    if gate is None or (rules.status == "insufficient_data" and rules.reason in QUALITY_REASONS):
        return rules
    p = gate.probability(acc, FS, None)
    if p is None:
        return rules
    if p >= hi:
        return rules if rules.status == "ok" else score_window(acc, FS, classify=False)
    return ScoreResult(status="insufficient_data", reason="voluntary_movement" if p <= lo else UNCERTAIN,
                       activity=rules.activity)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip", type=Path, help="one COPS-<n>.zip")
    ap.add_argument("--model", help="a .onnx model with its .meta.json next to it (default: rules only)")
    ap.add_argument("--cutoffs", help="override the model's cutoffs as 'not_tremor,tremor', e.g. 0.5,0.8")
    ap.add_argument("--wrist", choices=["affected", "left", "right", "both"], default="affected")
    ap.add_argument("--out", type=Path, default=Path("data/cops_eval"))
    a = ap.parse_args()
    gate, err = load_gate(a.model)
    if a.model and gate is None:
        raise SystemExit(f"model not loaded: {err}")
    lo, hi = (gate.not_tremor_at_or_below, gate.tremor_at_or_above) if gate else (0.0, 1.0)
    if a.cutoffs:
        lo, hi = (float(x) for x in a.cutoffs.split(","))
    z = zipfile.ZipFile(a.zip)
    sid = a.zip.stem
    side = affected_side(z, sid)
    wrists = ["left", "right"] if a.wrist == "both" or (a.wrist == "affected" and side is None) else \
        [side if a.wrist == "affected" else a.wrist]
    rows = diary(z, sid)
    name = f"{gate.version if gate else 'rules'}{'-' + a.cutoffs if a.cutoffs else ''}"
    print(f"{sid}: more affected arm {side or 'unknown'}; wrists tested: {', '.join(wrists)}; detector {name} "
          f"(tremor at p >= {hi:g}, not sure above {lo:g})")

    out_rows = []
    for wrist in wrists:
        col = "WearableDataLeftCSV" if wrist == "left" else "WearableDataRightCSV"
        points: list[TimelinePoint] = []
        open_end: datetime | None = None
        alerts_total = 0
        for r in rows:
            fname = (r.get(col) or "").strip()
            if not fname:
                continue
            day = int(re.match(r"(\d+)", r["Day"]).group(1))
            got = hour_signal(z, sid, fname)
            if got is None:
                continue
            acc, start = got
            hour_pts, concerns, alerts, was_concern = [], 0, 0, False
            # the person's usual tremor from their whole history so far (the tail below is too short for a week)
            usual = history.usual_tremor(points, T0 + timedelta(days=day, seconds=start))
            for i in range(0, len(acc) - WIN + 1, WIN):
                at = T0 + timedelta(days=day, seconds=start + i / FS)
                p = TimelinePoint(at=at, result=score(acc[i:i + WIN], gate, lo, hi))
                points.append(p)
                hour_pts.append(p)
                tail = points[-HISTORY_TAIL:]
                c = history.find_concern(tail) is not None
                if c and not was_concern:
                    concerns += 1
                was_concern = c
                ep, _, _ = history.find_episode(tail, usual=usual)
                if ep is not None:
                    if open_end is None or (ep.started_at - open_end).total_seconds() > history.ALERT_MERGE_S:
                        alerts += 1
                        alerts_total += 1
                    open_end = max(open_end or ep.ended_at, ep.ended_at)
            judged = [p for p in hour_pts if not (p.result.status == "insufficient_data" and p.result.reason in QUALITY_REASONS)]
            trem = [p for p in hour_pts if p.result.status == "ok" and (p.result.tremor_score or 0) >= history.ABS_MIN_SCORE]
            poss = [p for p in hour_pts if p.result.reason == UNCERTAIN]
            hz = [p.result.dominant_hz for p in trem if p.result.dominant_hz]
            ts = r.get("TremorScore", "NaN")
            out_rows.append({
                "subject": sid, "wrist": wrist, "affected": wrist == side, "day": day, "hour_start": int(start // 3600),
                "diary_tremor": "" if ts in ("NaN", "") else int(float(ts)), "diary_text": r.get("Tremor", ""),
                "windows": len(hour_pts), "judged": len(judged), "tremor_min": round(len(trem) / 6, 1),
                "possible_min": round(len(poss) / 6, 1), "median_hz": round(float(np.median(hz)), 2) if hz else "",
                "concerns": concerns, "alerts": alerts, "chronic": bool(usual and usual.chronic),
            })
        print(f"  {wrist} wrist: {sum(1 for x in out_rows if x['wrist'] == wrist)} hours, {alerts_total} alerts")

    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / f"{sid}-{name}.csv"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    print(f"Per-hour CSV: {path}\n")

    for wrist in wrists:
        hours = [x for x in out_rows if x["wrist"] == wrist and x["judged"] > 0]
        print(f"{wrist} wrist{' (more affected)' if wrist == side else ''}: by the patient's diary for that hour")
        print(f"  {'diary':16}{'hours':>6}{'tremor min/h':>14}{'not sure min/h':>16}{'hours with concern':>20}"
              f"{'alerts':>8}")
        for label, val in (("no tremor (0)", 0), ("weak (1)", 1), ("strong (2)", 2), ("no rating", "")):
            hs = [x for x in hours if x["diary_tremor"] == val]
            if not hs:
                continue
            print(f"  {label:16}{len(hs):>6}{np.mean([x['tremor_min'] for x in hs]):>14.1f}"
                  f"{np.mean([x['possible_min'] for x in hs]):>16.1f}"
                  f"{100 * np.mean([x['concerns'] > 0 for x in hs]):>19.0f}%{sum(x['alerts'] for x in hs):>8}")
        rated = [x for x in hours if x["diary_tremor"] != ""]
        if len({x["diary_tremor"] for x in rated}) > 1:
            pos = [x["tremor_min"] for x in rated if x["diary_tremor"] >= 1]
            neg = [x["tremor_min"] for x in rated if x["diary_tremor"] == 0]
            if pos and neg:
                v = np.array(pos + neg)
                order = v.argsort(kind="mergesort")
                rk = np.empty(len(v)); rk[order] = np.arange(1, len(v) + 1)
                for x in np.unique(v):
                    rk[v == x] = rk[v == x].mean()
                auc = (rk[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
                print(f"  AUC of tremor minutes per hour, diary tremor (1-2) vs none (0): {auc:.3f}")
        days = sorted({x["day"] for x in hours})
        print(f"  alerts per worn day: {sum(x['alerts'] for x in hours) / max(len(days), 1):.1f} over {len(days)} days\n")


if __name__ == "__main__":
    main()
