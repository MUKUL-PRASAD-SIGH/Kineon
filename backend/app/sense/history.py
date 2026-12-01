"""History-aware detection in two stages: concern after about a minute, an alert only for a long, steady run.

A single 10 s window can be fooled by brushing or a bumpy ride, and the model is strict, so a lone window proves
nothing either way. A window is "tremor-like" when it is scored as tremor at or above the person's own level, or
when the model was not sure (reason uncertain_activity: it leans towards tremor but is below its tremor cutoff):

  threshold = max(ABS_MIN_SCORE, personal baseline + ABOVE_BASELINE)

Stage 1, concern (shown in the app, nobody is called):
  at least CONCERN_MIN_WINDOWS tremor-like windows within the last CONCERN_LOOKBACK_S seconds.
Stage 2, sustained episode (opens an alert for the guardian), by either of two paths.
Path 1, one long steady run, all of:
  - over the last LOOKBACK_S seconds, at least MIN_RECEIVED windows arrived (a silent watch proves nothing),
  - at least SUSTAINED_SHARE of them are tremor-like,
  - the tremor-like windows form one run with no gap longer than MAX_GAP_S,
  - at least MIN_CONFIRMED of them are confirmed tremor (scored, not just "not sure"),
  - and their frequency is steady: at least STEADY_SHARE of the confirmed windows within STEADY_HZ of their median.
    Tremor keeps its rhythm; brushing, walking and hand exercises come and go and wander in frequency.
For chronic tremor (usual_tremor: a median worn hour of the past week with CHRONIC_MEDIAN_MIN or more tremor
minutes), an episode also needs the last hour to have more tremor than the person's own 90th-percentile hour:
an alert then means worse than usual, not tremor again.
Path 2, it keeps coming back: at least RECUR_MIN_BOUTS separate bouts (each at least BOUT_MIN_WINDOWS tremor-like
  windows with no gap over BOUT_GAP_S) within RECUR_LOOKBACK_S, with the same steady-frequency check across them.
  Rest tremor returns every time the hand rests; brushing or a forced shake happens once and does not come back.

The baseline is the median score of the person's own earlier windows (twin/baseline.py), taken from before the
look-back period so the episode cannot raise its own bar. For someone who already has tremor, this means an alert
says "worse than usual"; for someone without, it means "sustained tremor-like movement".
shortcut: every number below is a guess. On the training data, isolated brushing windows never formed a run or came back, and on
Monipar slight tremor sits around score 8 (so the floor of 10 lets clear runs of it through). Tune on real
recordings and on guardian verdicts (false positives and confirmed tremor) once alerts are in use.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from app.schemas import Episode, TimelinePoint
from app.twin.baseline import compute_baseline

UNSURE_REASON = "uncertain_activity"  # app.sense.model_gate.UNCERTAIN: the model leaned towards tremor, not enough

CONCERN_LOOKBACK_S = 60   # stage 1: about a minute (6 windows of 10 s)
CONCERN_MIN_WINDOWS = 3   # tremor-like windows inside that minute

LOOKBACK_S = 300          # stage 2: the long window, 5 minutes (30 windows of 10 s)
MIN_RECEIVED = 18         # windows that must have arrived in it (60%)
SUSTAINED_SHARE = 0.7     # share of the arrived windows that must be tremor-like
MAX_GAP_S = 60            # longest pause allowed inside the run
MIN_CONFIRMED = 6         # confirmed tremor windows needed, so frequency can be checked
STEADY_HZ = 1.5           # confirmed windows this close to their median frequency count as steady
STEADY_SHARE = 0.8        # share of confirmed windows that must be steady

RECUR_LOOKBACK_S = 900    # stage 2, second path: bouts that keep coming back within 15 minutes
BOUT_GAP_S = 30           # windows further apart than this start a new bout
BOUT_MIN_WINDOWS = 3      # a bout is at least a concern's worth of tremor-like windows
RECUR_MIN_BOUTS = 3       # separate bouts needed; brushing or a forced shake happens once, tremor comes back

ABS_MIN_SCORE = 10.0      # a window below this never counts, whatever the baseline (was 20: blocked slight tremor)
ABOVE_BASELINE = 15.0     # points above the person's usual score
ALERT_MERGE_S = 7200      # a new episode within 2 hours of an open alert extends it instead of alerting again
                          # (was 10 min: a week of home wear in COPS gave 14 alerts a day; 2 hours gave about 2)
MIN_BASELINE_WINDOWS = 20  # fewer earlier windows than this: no personal baseline yet, the floor alone applies

# Chronic tremor: alert on worse than usual, not on tremor being there (a tremor-dominant patient trembles most hours)
WINDOW_S = 10.0           # length of one watch window
CHRONIC_LOOKBACK_S = 7 * 86400  # the usual is taken from the past week
CHRONIC_MIN_WEAR_S = 1800 # an hour counts as worn with at least 30 minutes of readings
CHRONIC_MIN_WORN_HOURS = 24  # worn hours needed before the usual is trusted
CHRONIC_MEDIAN_MIN = 5.0  # a median worn hour with at least this many tremor minutes makes a person chronic
CHRONIC_PERCENTILE = 0.9  # for them, the last hour must beat their own 90th-percentile hour
CHRONIC_WINDOW_S = 3600   # 'the last hour'


@dataclass(frozen=True)
class Concern:
    since: datetime   # first tremor-like window of the current minute
    windows: int      # tremor-like windows in that minute


def _confirmed(p: TimelinePoint, bar: float) -> bool:
    r = p.result
    return r.status == "ok" and r.tremor_score is not None and r.tremor_score >= bar


def _tremor_like(p: TimelinePoint, bar: float) -> bool:
    return _confirmed(p, bar) or (p.result.status == "insufficient_data" and p.result.reason == UNSURE_REASON)


def threshold(baseline_score: float | None) -> float:
    if baseline_score is None:
        return ABS_MIN_SCORE
    return max(ABS_MIN_SCORE, baseline_score + ABOVE_BASELINE)


def personal_baseline(points: list[TimelinePoint], before: datetime) -> float | None:
    earlier = [p for p in points if p.at < before]
    b = compute_baseline("", earlier)
    return b.median_score if b.windows_seen >= MIN_BASELINE_WINDOWS else None


def find_episode(points: list[TimelinePoint], now: datetime | None = None,
                 usual: "Usual | None | str" = "auto") -> tuple[Episode | None, float, float | None]:
    """(episode or None, threshold used, baseline used). `points` is the person's history, oldest first.

    `now` defaults to the newest window, not the clock: watch windows can arrive minutes late. `usual` is the
    person's usual tremor (usual_tremor); "auto" works it out from `points`, a caller replaying data can pass it.
    """
    if not points:
        return None, threshold(None), None
    now = now or max(p.at for p in points)
    start = now - timedelta(seconds=LOOKBACK_S)
    base = personal_baseline(points, start)
    bar = threshold(base)
    recent = sorted((p for p in points if start <= p.at <= now), key=lambda p: p.at)
    found, fbar, fbase = _continuous(recent, bar, base), bar, base
    if found is None:
        # Path 2: the same tremor keeps coming back in separate bouts (each rest, each time the arm is held out),
        # while a forced or everyday movement happens once. Judged over a longer look-back, against its own baseline.
        rstart = now - timedelta(seconds=RECUR_LOOKBACK_S)
        fbase = personal_baseline(points, rstart)
        fbar = threshold(fbase)
        found = _recurring(sorted((p for p in points if rstart <= p.at <= now), key=lambda p: p.at), fbar, fbase)
    if found is None:
        return None, bar, base
    # Someone whose usual day has a lot of tremor would be alerted all day. For them an episode counts only when
    # the last hour has more tremor than their own usual busy hour.
    u = usual_tremor(points, now - timedelta(seconds=CHRONIC_WINDOW_S)) if usual == "auto" else usual
    if u is not None and u.chronic and _tremor_minutes(points, now - timedelta(seconds=CHRONIC_WINDOW_S), now) \
            <= u.hourly_minutes:
        return None, bar, base
    return found, fbar, fbase


@dataclass(frozen=True)
class Usual:
    chronic: bool          # the person's median worn hour has at least CHRONIC_MEDIAN_MIN minutes of tremor
    hourly_minutes: float  # their CHRONIC_PERCENTILE hour: the tremor minutes an hour must beat when chronic
    worn_hours: int


def _tremor_minutes(points: list[TimelinePoint], start: datetime, end: datetime) -> float:
    return sum(1 for p in points if start <= p.at <= end and _confirmed(p, ABS_MIN_SCORE)) * WINDOW_S / 60


def usual_tremor(points: list[TimelinePoint], before: datetime) -> Usual | None:
    """The person's usual tremor minutes per worn clock hour over the week before `before` (None: too little wear)."""
    start = before - timedelta(seconds=CHRONIC_LOOKBACK_S)
    worn: dict[int, int] = {}
    trem: dict[int, int] = {}
    for p in points:
        if start <= p.at < before:
            h = int(p.at.timestamp() // 3600)
            worn[h] = worn.get(h, 0) + 1
            if _confirmed(p, ABS_MIN_SCORE):
                trem[h] = trem.get(h, 0) + 1
    hours = [h for h, n in worn.items() if n * WINDOW_S >= CHRONIC_MIN_WEAR_S]
    if len(hours) < CHRONIC_MIN_WORN_HOURS:
        return None
    mins = sorted(trem.get(h, 0) * WINDOW_S / 60 for h in hours)
    return Usual(chronic=median(mins) >= CHRONIC_MEDIAN_MIN,
                 hourly_minutes=mins[int(CHRONIC_PERCENTILE * (len(mins) - 1))], worn_hours=len(hours))


def _steady(confirmed: list[TimelinePoint]) -> bool:
    """Enough confirmed tremor windows, and they keep one rhythm."""
    hz = [p.result.dominant_hz for p in confirmed if p.result.dominant_hz is not None]
    if len(hz) < MIN_CONFIRMED:
        return False
    mid = median(hz)
    return sum(abs(h - mid) <= STEADY_HZ for h in hz) >= STEADY_SHARE * len(hz)


def _episode(recent, like, confirmed, bar, base) -> Episode:
    return Episode(
        started_at=like[0].at, ended_at=like[-1].at, windows=len(recent), tremor_windows=len(like),
        mean_score=round(sum(p.result.tremor_score for p in confirmed) / len(confirmed), 1),
        threshold=round(bar, 1), baseline_score=base,
    )


def _continuous(recent: list[TimelinePoint], bar: float, base: float | None) -> Episode | None:
    """Path 1: one long, steady run."""
    like = [p for p in recent if _tremor_like(p, bar)]
    confirmed = [p for p in like if _confirmed(p, bar)]
    if len(recent) < MIN_RECEIVED or len(like) < SUSTAINED_SHARE * len(recent) or len(confirmed) < MIN_CONFIRMED:
        return None
    if any((b.at - a.at).total_seconds() > MAX_GAP_S for a, b in zip(like, like[1:])):
        return None
    return _episode(recent, like, confirmed, bar, base) if _steady(confirmed) else None


def bouts(points: list[TimelinePoint], bar: float) -> list[list[TimelinePoint]]:
    """Tremor-like windows grouped into bouts (no gap over BOUT_GAP_S inside one); a bout needs BOUT_MIN_WINDOWS."""
    out, cur = [], []
    for p in (p for p in points if _tremor_like(p, bar)):
        if cur and (p.at - cur[-1].at).total_seconds() > BOUT_GAP_S:
            out.append(cur)
            cur = []
        cur.append(p)
    if cur:
        out.append(cur)
    return [b for b in out if len(b) >= BOUT_MIN_WINDOWS]


def _recurring(recent: list[TimelinePoint], bar: float, base: float | None) -> Episode | None:
    """Path 2: at least RECUR_MIN_BOUTS separate bouts, with one rhythm across them."""
    found = bouts(recent, bar)
    if len(found) < RECUR_MIN_BOUTS:
        return None
    like = [p for b in found for p in b]
    confirmed = [p for p in like if _confirmed(p, bar)]
    return _episode(recent, like, confirmed, bar, base) if _steady(confirmed) else None


def concern_bar(points: list[TimelinePoint], now: datetime) -> float:
    """The score a window must reach to count as tremor-like at `now`, as find_concern uses it."""
    return threshold(personal_baseline(points, now - timedelta(seconds=LOOKBACK_S)))


def tremor_like(p: TimelinePoint, bar: float) -> bool:
    """Confirmed tremor at or above the bar, or a window the model was not sure about."""
    return _tremor_like(p, bar)


def find_concern(points: list[TimelinePoint], now: datetime | None = None) -> Concern | None:
    """Stage 1: about a minute of tremor-like windows. Shown as a concern; it never opens an alert by itself."""
    if not points:
        return None
    now = now or max(p.at for p in points)
    start = now - timedelta(seconds=CONCERN_LOOKBACK_S)
    bar = threshold(personal_baseline(points, now - timedelta(seconds=LOOKBACK_S)))
    like = sorted((p.at for p in points if start <= p.at <= now and _tremor_like(p, bar)))
    if len(like) < CONCERN_MIN_WINDOWS:
        return None
    return Concern(since=like[0], windows=len(like))
