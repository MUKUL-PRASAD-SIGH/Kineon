"""History-aware detection: one tremor-like window is a measurement, a sustained run of them is an episode.

A single 10 s window can be fooled by brushing or a bumpy ride. A real tremor episode keeps going, so an alert
needs several tremor windows close together, each above the person's own usual level:

  threshold = max(ABS_MIN_SCORE, personal baseline + ABOVE_BASELINE)
  episode   = at least MIN_TREMOR_WINDOWS windows at or above the threshold within the last LOOKBACK_S seconds

The baseline is the median score of the person's own earlier windows (twin/baseline.py), taken from before the
look-back period so the episode cannot raise its own bar. For someone who already has tremor, this means an alert
says "worse than usual"; for someone without, it means "sustained tremor-like movement".
shortcut: all four numbers are guesses. Tune them on real recordings and on guardian verdicts (false positives
and confirmed tremor) once alerts are in use.
"""
from datetime import datetime, timedelta

from app.schemas import Episode, TimelinePoint
from app.twin.baseline import compute_baseline

LOOKBACK_S = 120          # how far back an episode looks: 12 windows of 10 s
MIN_TREMOR_WINDOWS = 3    # tremor windows needed inside the look-back
ABS_MIN_SCORE = 20.0      # a window below this never counts, whatever the baseline
ABOVE_BASELINE = 15.0     # points above the person's usual score
ALERT_MERGE_S = 600       # a new episode within 10 minutes of an open alert extends it instead of alerting again
MIN_BASELINE_WINDOWS = 20  # fewer earlier windows than this: no personal baseline yet, the floor alone applies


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
    recent = [p for p in points if start <= p.at <= now]
    hits = [p for p in recent if p.result.status == "ok" and p.result.tremor_score is not None
            and p.result.tremor_score >= bar]
    if len(hits) < MIN_TREMOR_WINDOWS:
        return None, bar, base
    episode = Episode(
        started_at=hits[0].at, ended_at=hits[-1].at, windows=len(recent), tremor_windows=len(hits),
        mean_score=round(sum(p.result.tremor_score for p in hits) / len(hits), 1),
        threshold=round(bar, 1), baseline_score=base,
    )
    return episode, bar, base
