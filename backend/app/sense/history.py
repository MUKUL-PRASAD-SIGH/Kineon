"""History-aware detection in two stages: concern after about a minute, an alert only for a long, steady run.

A single 10 s window can be fooled by brushing or a bumpy ride, and the model is strict, so a lone window proves
nothing either way. A window is "tremor-like" when it is scored as tremor at or above the person's own level, or
when the model was not sure (reason uncertain_activity: it leans towards tremor but is below its tremor cutoff):

  threshold = max(ABS_MIN_SCORE, personal baseline + ABOVE_BASELINE)

Stage 1, concern (shown in the app, nobody is called):
  at least CONCERN_MIN_WINDOWS tremor-like windows within the last CONCERN_LOOKBACK_S seconds.
Stage 2, sustained episode (opens an alert for the guardian), all of:
  - over the last LOOKBACK_S seconds, at least MIN_RECEIVED windows arrived (a silent watch proves nothing),
  - at least SUSTAINED_SHARE of them are tremor-like,
  - the tremor-like windows form one run with no gap longer than MAX_GAP_S,
  - at least MIN_CONFIRMED of them are confirmed tremor (scored, not just "not sure"),
  - and their frequency is steady: at least STEADY_SHARE of the confirmed windows within STEADY_HZ of their median.
    Tremor keeps its rhythm; brushing, walking and hand exercises come and go and wander in frequency.

The baseline is the median score of the person's own earlier windows (twin/baseline.py), taken from before the
look-back period so the episode cannot raise its own bar. For someone who already has tremor, this means an alert
says "worse than usual"; for someone without, it means "sustained tremor-like movement".
shortcut: every number below is a guess. On the training data, isolated brushing windows never formed a run, and on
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

ABS_MIN_SCORE = 10.0      # a window below this never counts, whatever the baseline (was 20: blocked slight tremor)
ABOVE_BASELINE = 15.0     # points above the person's usual score
ALERT_MERGE_S = 600       # a new episode within 10 minutes of an open alert extends it instead of alerting again
MIN_BASELINE_WINDOWS = 20  # fewer earlier windows than this: no personal baseline yet, the floor alone applies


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


def find_episode(points: list[TimelinePoint], now: datetime | None = None) -> tuple[Episode | None, float, float | None]:
    """(episode or None, threshold used, baseline used). `points` is the person's history, oldest first.

    `now` defaults to the newest window, not the clock: watch windows can arrive minutes late.
    """
    if not points:
        return None, threshold(None), None
    now = now or max(p.at for p in points)
    start = now - timedelta(seconds=LOOKBACK_S)
    base = personal_baseline(points, start)
    bar = threshold(base)
    recent = sorted((p for p in points if start <= p.at <= now), key=lambda p: p.at)
    like = [p for p in recent if _tremor_like(p, bar)]
    confirmed = [p for p in like if _confirmed(p, bar)]
    if len(recent) < MIN_RECEIVED or len(like) < SUSTAINED_SHARE * len(recent) or len(confirmed) < MIN_CONFIRMED:
        return None, bar, base
    if any((b.at - a.at).total_seconds() > MAX_GAP_S for a, b in zip(like, like[1:])):
        return None, bar, base
    hz = [p.result.dominant_hz for p in confirmed if p.result.dominant_hz is not None]
    if len(hz) < MIN_CONFIRMED:
        return None, bar, base
    mid = median(hz)
    if sum(abs(h - mid) <= STEADY_HZ for h in hz) < STEADY_SHARE * len(hz):
        return None, bar, base
    episode = Episode(
        started_at=like[0].at, ended_at=like[-1].at, windows=len(recent), tremor_windows=len(like),
        mean_score=round(sum(p.result.tremor_score for p in confirmed) / len(confirmed), 1),
        threshold=round(bar, 1), baseline_score=base,
    )
    return episode, bar, base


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
