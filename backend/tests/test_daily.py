"""Daily summary: worn time, tremor minutes, rhythm, worst hour and bouts per local day."""
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

import app.main as main
from app.schemas import ScoreResult, TimelinePoint
from app.sense import daily
from tests.synth import window
from tests.test_monitoring import _body, patient

client = TestClient(main.app)
DAY = datetime(2026, 12, 1, tzinfo=UTC)


def _p(at, status="ok", score=None, hz=None, reason=None):
    return TimelinePoint(at=at, result=ScoreResult(status=status, reason=reason, tremor_score=score, dominant_hz=hz))


def test_minutes_rhythm_worst_hour_and_bouts():
    nine = DAY + timedelta(hours=9)
    pts = [_p(nine + timedelta(seconds=10 * i), score=60, hz=4.5) for i in range(12)]          # 2 min tremor at 9:00
    pts += [_p(nine + timedelta(minutes=30, seconds=10 * i), score=3, hz=2.0) for i in range(30)]  # 5 min quiet
    pts += [_p(nine + timedelta(hours=5, seconds=10 * i), score=40, hz=5.5) for i in range(6)]  # 1 min tremor at 14:00
    pts += [_p(nine + timedelta(hours=6, seconds=10 * i), status="insufficient_data", reason="uncertain_activity")
            for i in range(6)]                                                                     # 1 min not sure
    pts += [_p(nine + timedelta(hours=7, seconds=10 * i), status="insufficient_data", reason="no_motion_signal")
            for i in range(6)]                                                                     # 1 min watch off
    (d,) = daily.summarise(pts, [], days=1, today=date(2026, 12, 1))
    assert d.worn_minutes == 10.0 and d.judged_minutes == 9.0
    assert d.tremor_minutes == 3.0 and d.possible_tremor_minutes == 1.0  # "not sure" is shown apart, never added
    assert d.tremor_share == round(18 / 54, 3) and d.median_hz == 4.5 and d.worst_hour == 9
    assert d.hourly_tremor_minutes[9] == 2.0 and d.hourly_tremor_minutes[14] == 1.0 and len(d.hourly_tremor_minutes) == 24
    assert d.tremor_bouts == 3 and d.longest_bout_minutes == 2.0  # two tremor bouts and one not-sure bout


def test_local_days_and_empty_days():
    late = DAY + timedelta(hours=20)  # 20:00 UTC is 01:30 the next day in India (+5:30)
    pts = [_p(late + timedelta(seconds=10 * i), score=50, hz=5.0) for i in range(6)]
    utc = daily.summarise(pts, [], days=3, today=date(2026, 12, 2))
    ist = daily.summarise(pts, [], days=3, tz_offset_minutes=330, today=date(2026, 12, 2))
    assert [d.date for d in utc] == [date(2026, 12, 2), date(2026, 12, 1), date(2026, 11, 30)]  # newest first
    assert utc[1].tremor_minutes == 1.0 and ist[0].tremor_minutes == 1.0 and ist[0].worst_hour == 1
    assert utc[2].worn_minutes == 0 and utc[2].tremor_share is None and utc[2].median_hz is None


def test_daily_api_needs_sign_in_and_counts_watch_windows():
    pid = "daily-api"
    h = patient(pid)
    now = datetime.now(UTC).replace(microsecond=0)
    for i in range(6):
        client.post("/v1/windows", json=_body(pid, window(tremor_hz=5, tremor_amp=0.1, seed=i), 0) |
                    {"started_at": (now - timedelta(seconds=60 - 10 * i)).isoformat()})
    assert client.get(f"/v2/patients/{pid}/daily").status_code == 401
    r = client.get(f"/v2/patients/{pid}/daily?days=2", headers=h).json()
    assert r["patient_id"] == pid and len(r["days"]) == 2
    today = r["days"][0]
    assert today["worn_minutes"] == 1.0 and today["tremor_minutes"] == 1.0 and 4.5 <= today["median_hz"] <= 5.5
    assert client.get(f"/v2/doctor/patients/{pid}/daily").status_code == 401  # doctors need the clinic key
