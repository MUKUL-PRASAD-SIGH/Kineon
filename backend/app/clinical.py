"""Clinical replay: play a real patient's recorded watch data into a patient id, window by window, through the same
path as a watch upload (/v1/windows: scoring, model gate, history, alerts, guardian). Only the sensor is replaced.

Cases are JSON files cut from public clinical datasets by scripts/make_clinical_cases.py (default
data/clinical_cases, outside Git). Off unless KINEON_CLINICAL_REPLAY=1: it writes readings into a patient's history,
so it is for a demo patient on a demo server only. Every replay is written to the audit log, and clients show
REPLAY_LABEL while one runs: the readings are a real patient's, not this watch's.
"""
import json
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.schemas import ClinicalCase, ClinicalCaseSource, ClinicalReplay, MotionWindow

REAL_TIME_S = 10.0  # one window per 10 s, as the watch sends them
REPLAY_LABEL = "Replay of a real patient's recording, not this watch's sensor"


def enabled() -> bool:
    return os.environ.get("KINEON_CLINICAL_REPLAY") == "1"


def _dir() -> Path:
    return Path(os.environ.get("KINEON_CLINICAL_CASES", "data/clinical_cases"))


def _summary(c: dict) -> ClinicalCase:
    w = c["windows"]
    return ClinicalCase(id=c["id"], title=c["title"], person=c["person"], description=c["description"],
                        source=ClinicalCaseSource(**c["source"]), windows=len(w),
                        duration_s=len(w) * c["window_s"],
                        clinician_tremor_windows=sum((x.get("clinician_grade") or 0) >= 1 for x in w))


def load(case_id: str) -> dict | None:
    if not case_id.replace("-", "").isalnum():  # a file name, never a path
        return None
    p = _dir() / f"{case_id}.json"
    return json.loads(p.read_text()) if p.is_file() else None


def cases() -> list[ClinicalCase]:
    d = _dir()
    return [_summary(json.loads(p.read_text())) for p in sorted(d.glob("*.json"))] if d.is_dir() else []


class Replay:
    """One case playing into one patient id, in a background thread."""

    def __init__(self, pid: str, case: dict, seconds_between: float, feed: Callable[[MotionWindow], None]):
        self.pid, self.case, self.every, self.feed = pid, case, seconds_between, feed
        self.played = 0
        self.started_at = datetime.now(UTC)
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def _run(self) -> None:
        w = self.case["windows"]
        step = self.case["window_s"]
        # Windows keep the recording's own spacing. Played faster than real time, they are dated back so that none
        # is dated after it arrives and the last one is dated now.
        t0 = self.started_at - timedelta(seconds=(len(w) - 1) * max(step - self.every, 0.0))
        for i, x in enumerate(w):
            if self._stop.is_set():
                return
            try:
                self.feed(MotionWindow(patient_id=self.pid, started_at=t0 + timedelta(seconds=x["offset_s"]),
                                       sample_rate_hz=self.case["sample_rate_hz"], accel=x["accel"], source="watch"))
            except Exception as e:  # report it on the status, never crash the server
                self.error = str(e)[:200]
                return
            self.played = i + 1
            if i + 1 < len(w) and self._stop.wait(self.every):
                return

    def status(self) -> ClinicalReplay:
        w = self.case["windows"][:self.played]
        return ClinicalReplay(patient_id=self.pid, case=_summary(self.case), label=REPLAY_LABEL,
                              running=self.running, played=self.played, total=len(self.case["windows"]),
                              seconds_between=self.every, started_at=self.started_at,
                              clinician_tremor_played=sum((x.get("clinician_grade") or 0) >= 1 for x in w),
                              current_exercise=w[-1].get("exercise") if w else None,
                              current_clinician_grade=w[-1].get("clinician_grade") if w else None,
                              error=self.error)


_replays: dict[str, Replay] = {}
_lock = threading.Lock()


def start(pid: str, case: dict, seconds_between: float, feed: Callable[[MotionWindow], None]) -> Replay | None:
    """Start a replay; None if one is already running for this patient id."""
    with _lock:
        old = _replays.get(pid)
        if old is not None and old.running:
            return None
        r = _replays[pid] = Replay(pid, case, seconds_between, feed)
    r.start()
    return r


def get(pid: str) -> Replay | None:
    return _replays.get(pid)


def wait_all(timeout: float = 10.0) -> None:
    """Tests: wait for running replays to finish."""
    end = time.monotonic() + timeout
    for r in list(_replays.values()):
        r.join(max(end - time.monotonic(), 0))
