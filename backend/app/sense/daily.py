"""Daily summary of watch readings: how long the watch was worn, how much of that was tremor, and its rhythm.

Clinical wearable studies report tremor as time per day rather than single alarms, because one missed or extra
10 s window hardly moves a daily total. This turns the person's scored watch windows (Store.history) into one row
per local day:

  worn        every watch window that arrived, refused or not
  judged      windows that passed the quality gate (a loose watch or no signal is not judged)
  tremor      confirmed tremor: scored, at or above history.ABS_MIN_SCORE
  possible    the model was not sure (it leaned towards tremor below its cutoff); shown apart, never added in
  bouts       tremor-like bouts as history.bouts() finds them (the same bouts that can open an alert)

Times are minutes, from the window count times WINDOW_S (watch windows are about 10 s). Hours are local, from
tz_offset_minutes. It is a summary for the doctor, not a diagnosis.
"""
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from app.schemas import Alert, DaySummary, TimelinePoint
from app.sense import history
from app.sense.score import QUALITY_REASONS

WINDOW_S = 10.0  # shortcut: watch windows are ~10.24 s; the API does not carry a window length per point


def _minutes(n: int) -> float:
    return round(n * WINDOW_S / 60, 1)


def _local(at: datetime, tz: timedelta) -> datetime:
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC) + tz


def _confirmed(p: TimelinePoint) -> bool:
    r = p.result
    return r.status == "ok" and r.tremor_score is not None and r.tremor_score >= history.ABS_MIN_SCORE


def _possible(p: TimelinePoint) -> bool:
    return p.result.status == "insufficient_data" and p.result.reason == history.UNSURE_REASON


def summarise(points: list[TimelinePoint], alerts: list[Alert], days: int = 14, tz_offset_minutes: int = 0,
              today: date | None = None) -> list[DaySummary]:
    """One row per local day, newest first, for the last `days` days (days with no readings included, all zero)."""
    tz = timedelta(minutes=tz_offset_minutes)
    today = today or (datetime.now(UTC) + tz).date()
    first = today - timedelta(days=days - 1)
    by_day: dict[date, list[TimelinePoint]] = defaultdict(list)
    for p in points:
        d = _local(p.at, tz).date()
        if first <= d <= today:
            by_day[d].append(p)
    alerts_by_day: dict[date, int] = defaultdict(int)
    for a in alerts:
        alerts_by_day[_local(a.started_at, tz).date()] += 1

    out = []
    for i in range(days):
        d = today - timedelta(days=i)
        pts = sorted(by_day.get(d, []), key=lambda p: p.at)
        judged = [p for p in pts if not (p.result.status == "insufficient_data"
                                         and p.result.reason in QUALITY_REASONS)]
        tremor = [p for p in pts if _confirmed(p)]
        possible = [p for p in pts if _possible(p)]
        hourly = [0] * 24
        for p in tremor:
            hourly[_local(p.at, tz).hour] += 1
        hz = [p.result.dominant_hz for p in tremor if p.result.dominant_hz is not None]
        scores = sorted(p.result.tremor_score for p in tremor)
        found = history.bouts(pts, history.ABS_MIN_SCORE)
        out.append(DaySummary(
            date=d,
            worn_minutes=_minutes(len(pts)),
            judged_minutes=_minutes(len(judged)),
            tremor_minutes=_minutes(len(tremor)),
            possible_tremor_minutes=_minutes(len(possible)),
            tremor_share=round(len(tremor) / len(judged), 3) if judged else None,
            median_hz=round(median(hz), 2) if hz else None,
            median_score=round(median(scores), 1) if scores else None,
            high_score=round(scores[int(0.9 * (len(scores) - 1))], 1) if scores else None,
            worst_hour=max(range(24), key=lambda h: hourly[h]) if tremor else None,
            hourly_tremor_minutes=[_minutes(n) for n in hourly],
            tremor_bouts=len(found),
            longest_bout_minutes=max((_minutes(len(b)) for b in found), default=0.0),
            alerts=alerts_by_day.get(d, 0),
        ))
    return out
