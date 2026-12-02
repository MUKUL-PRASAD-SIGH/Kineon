"""The visit summary: what a neurologist reads before a visit, on one page (dashboard /clinic and the signed PDF).

Built only from numbers computed here, no free text: tremor time per day and its share of judged time (as clinical
wearables report it), when in the day tremor is high, how tremor changes after each dose, how much the watch was
worn, emergencies, and optionally before vs after a medication change. Findings are observations; they never say
that a dose caused a change. The caveats are always included.
"""
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from app.schemas import DoseEvent, Emergency, TimelinePoint, VisitBin, VisitDay, VisitPeriod, VisitSummary
from app.sense import daily
from app.sense.score import QUALITY_REASONS

# shortcut: chosen for a demo; review with a neurologist.
MIN_WORN_MINUTES_PER_DAY = 60   # below this a day's totals are too thin to compare
DOSE_WINDOW_MIN = 360           # after-dose view: 6 hours in half hours
MIN_BIN_READINGS = 5            # a bin with fewer judged readings is shown empty
WEARING_OFF_MARGIN = 0.10       # later after a dose, the tremor share must be this much higher to mention it
CHANGE_MARGIN = 0.15            # a relative change in tremor share smaller than this is reported as similar

CAVEATS = [
    "Tracking, not a diagnosis. The doctor makes every medical decision.",
    "Tremor time is a lower bound: the model is tuned for no false alarms, so it misses much slight tremor "
    "(on the Monipar external test it found about 20% of mild tremor windows and almost no slight ones).",
    "The 0-100 score is not calibrated against clinical ratings such as MDS-UPDRS; compare it only within this "
    "patient, over time.",
    "Readings where the arm was moving, the watch was loose or the model was not sure are not counted as tremor. "
    "Shares are of judged time, so they do not depend on how long the watch was worn.",
    "Dose timing comes from the patient's own log; after-dose patterns are observations, not proof of an effect.",
]


def _judged(p: TimelinePoint) -> bool:
    return not (p.result.status == "insufficient_data" and p.result.reason in QUALITY_REASONS)


def _share(points: list[TimelinePoint]) -> tuple[float | None, int]:
    judged = [p for p in points if _judged(p)]
    if len(judged) < MIN_BIN_READINGS:
        return None, len(judged)
    return round(sum(daily._confirmed(p) for p in judged) / len(judged), 3), len(judged)


def _period(points: list[TimelinePoint], start: date, end: date, tz: timedelta,
            emergencies: list[Emergency]) -> VisitPeriod:
    by_day: dict[date, list[TimelinePoint]] = defaultdict(list)
    for p in points:
        d = daily._local(p.at, tz).date()
        if start <= d <= end:
            by_day[d].append(p)
    worn_days = [d for d, pts in by_day.items() if daily._minutes(len(pts)) >= MIN_WORN_MINUTES_PER_DAY]
    pts = [p for d in worn_days for p in by_day[d]]
    judged = [p for p in pts if _judged(p)]
    tremor = [p for p in pts if daily._confirmed(p)]
    possible = [p for p in pts if daily._possible(p)]
    n = len(worn_days)
    ems = [e for e in emergencies if not e.simulated and start <= daily._local(e.started_at, tz).date() <= end]
    hz = [p.result.dominant_hz for p in tremor if p.result.dominant_hz]
    return VisitPeriod(
        start=start, end=end, days_with_readings=n,
        worn_minutes_per_day=round(daily._minutes(len(pts)) / n, 1) if n else None,
        judged_minutes_per_day=round(daily._minutes(len(judged)) / n, 1) if n else None,
        tremor_minutes_per_day=round(daily._minutes(len(tremor)) / n, 1) if n else None,
        possible_minutes_per_day=round(daily._minutes(len(possible)) / n, 1) if n else None,
        tremor_share=round(len(tremor) / len(judged), 3) if judged else None,
        median_hz=round(median(hz), 2) if hz else None,
        median_score=round(median(p.result.tremor_score for p in tremor), 1) if tremor else None,
        emergencies=len(ems), false_alarms=sum(e.state == "false_alarm" for e in ems),
    )


def _hour(h: int) -> str:
    return "12 am" if h == 0 else "12 pm" if h == 12 else f"{h} am" if h < 12 else f"{h - 12} pm"


def _span(m: int) -> str:
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def _dur(minutes: float) -> str:
    m = round(minutes)
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def build(pid: str, points: list[TimelinePoint], doses: list[DoseEvent], emergencies: list[Emergency], *,
          illustrative: bool, days: int = 28, tz_offset_minutes: int = 0, change_date: date | None = None,
          today: date | None = None) -> VisitSummary:
    tz = timedelta(minutes=tz_offset_minutes)
    today = today or (datetime.now(UTC) + tz).date()
    start = today - timedelta(days=days - 1)
    inside = [p for p in points if start <= daily._local(p.at, tz).date() <= today]
    period = _period(points, start, today, tz, emergencies)

    rows = daily.summarise(points, [], days, tz_offset_minutes, today=today)
    day_rows = [VisitDay(date=r.date, worn_minutes=r.worn_minutes, judged_minutes=r.judged_minutes,
                         tremor_minutes=r.tremor_minutes, possible_minutes=r.possible_tremor_minutes)
                for r in reversed(rows)]

    by_hour_pts: dict[int, list[TimelinePoint]] = defaultdict(list)
    for p in inside:
        by_hour_pts[daily._local(p.at, tz).hour].append(p)
    by_hour = [VisitBin(label=_hour(h), tremor_share=_share(by_hour_pts[h])[0], readings=_share(by_hour_pts[h])[1])
               for h in range(24)]

    dose_times = sorted(d.taken_at for d in doses if start <= daily._local(d.taken_at, tz).date() <= today)
    bins: dict[int, list[TimelinePoint]] = defaultdict(list)
    for p in inside:
        before = [d for d in dose_times if d <= p.at]
        if before:
            minutes = (p.at - before[-1]).total_seconds() / 60
            if minutes < DOSE_WINDOW_MIN:
                bins[int(minutes // 30)].append(p)
    after_dose = [VisitBin(label=f"{_span(30 * i)}–{_span(30 * i + 30)}", tremor_share=_share(bins[i])[0],
                           readings=_share(bins[i])[1]) for i in range(DOSE_WINDOW_MIN // 30)]

    before = after = change = None
    if change_date:
        span = days
        before = _period(points, change_date - timedelta(days=span), change_date - timedelta(days=1), tz, emergencies)
        after = _period(points, change_date, min(today, change_date + timedelta(days=span - 1)), tz, emergencies)
        if before.tremor_share and after.tremor_share is not None:
            change = round(after.tremor_share / before.tremor_share - 1, 3)

    return VisitSummary(
        patient_id=pid, illustrative=illustrative, generated_at=datetime.now(UTC), tz_offset_minutes=tz_offset_minutes,
        period=period, days=day_rows, by_hour=by_hour, after_dose=after_dose, doses=len(dose_times),
        change_date=change_date, before=before, after=after, change_in_tremor_share=change,
        findings=findings(period, by_hour, after_dose, len(dose_times), before, after, change, days),
        caveats=CAVEATS,
    )


def findings(period: VisitPeriod, by_hour: list[VisitBin], after_dose: list[VisitBin], n_doses: int,
             before: VisitPeriod | None, after: VisitPeriod | None, change: float | None, days: int) -> list[str]:
    """Plain sentences from the numbers. Observations only."""
    out: list[str] = []
    if not period.days_with_readings:
        return [f"No day in the last {days} days had at least {MIN_WORN_MINUTES_PER_DAY} minutes of watch readings."]
    out.append(f"Watch worn on {period.days_with_readings} of {days} days, about "
               f"{_dur(period.worn_minutes_per_day)} a day with readings; "
               f"{_dur(period.judged_minutes_per_day)} a day could be judged.")
    if period.tremor_share is not None:
        out.append(f"Tremor in {_pct(period.tremor_share)} of judged time, about {_dur(period.tremor_minutes_per_day)} "
                   f"a day" + (f", typically at {period.median_hz:.1f} Hz." if period.median_hz else ".")
                   + (f" A further {_dur(period.possible_minutes_per_day)} a day was possible tremor (model not sure)."
                      if period.possible_minutes_per_day else ""))
    hours = [b for b in by_hour if b.tremor_share is not None]
    if len(hours) >= 3:
        top = sorted(hours, key=lambda b: b.tremor_share, reverse=True)[:2]
        out.append(f"Tremor is most frequent around {top[0].label} ({_pct(top[0].tremor_share)} of judged time)"
                   + (f" and {top[1].label} ({_pct(top[1].tremor_share)})." if len(top) > 1 else "."))
    early = [b.tremor_share for b in after_dose[:4] if b.tremor_share is not None]  # first 2 hours
    late = [(b.label, b.tremor_share) for b in after_dose[4:] if b.tremor_share is not None]
    if n_doses and early and late:
        base = sum(early) / len(early)
        peak = max(late, key=lambda x: x[1])
        if peak[1] > base + WEARING_OFF_MARGIN:
            out.append(f"Tremor is more frequent later after a dose: {_pct(peak[1])} of judged time at {peak[0]} after "
                       f"the most recent dose, against {_pct(base)} in the first 2 hours ({n_doses} doses logged). "
                       "This pattern can suggest wearing-off; it is an observation only.")
        else:
            out.append(f"Tremor frequency is similar through the 6 hours after a dose ({n_doses} doses logged).")
    elif not n_doses:
        out.append("No doses were logged, so tremor cannot be related to medication timing.")
    if before and after and change is not None and before.days_with_readings and after.days_with_readings:
        direction = ("less" if change < 0 else "more") if abs(change) >= CHANGE_MARGIN else None
        out.append(f"Since {after.start:%d %b}: tremor in {_pct(after.tremor_share)} of judged time, against "
                   f"{_pct(before.tremor_share)} before ({after.days_with_readings} and {before.days_with_readings} days "
                   "with readings). " + (f"That is {abs(round(100 * change))}% {direction} tremor time."
                                         if direction else "That is similar."))
    if period.emergencies:
        out.append(f"{period.emergencies} guardian emergenc{'y' if period.emergencies == 1 else 'ies'} "
                   f"({period.false_alarms} called a false alarm).")
    return out
