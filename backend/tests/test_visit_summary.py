"""The visit summary: tremor share of judged time, by hour and after doses, before/after a change, the caveats, and
the signed exports (one-page PDF, interactive HTML, daily CSV)."""
import hashlib
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

import app.main as main
from app.report import visit
from app.schemas import DoseEvent, ScoreResult, TimelinePoint
from tests.test_clinic import _shared

client = TestClient(main.app)
TODAY = date(2026, 12, 1)


def _pt(at: datetime, tremor: bool) -> TimelinePoint:
    r = ScoreResult(status="ok", tremor_score=50.0, dominant_hz=5.0) if tremor else \
        ScoreResult(status="insufficient_data", reason="voluntary_movement")
    return TimelinePoint(at=at, result=r)


def _week(start: date, days: int, tremor_after_hours: float):
    """Doses at 8 and 14 h; a reading every 10 s from 8 to 20 h; tremor once a dose is older than the given hours."""
    points, doses = [], []
    for i in range(days):
        day = datetime.combine(start + timedelta(days=i), datetime.min.time(), UTC)
        doses += [DoseEvent(taken_at=day + timedelta(hours=h), label="Levodopa") for h in (8, 14)]
        t = day + timedelta(hours=8)
        while t < day + timedelta(hours=20):
            since = (t - day).total_seconds() / 3600 - (14 if t >= day + timedelta(hours=14) else 8)
            points.append(_pt(t, tremor=since >= tremor_after_hours and int(t.timestamp()) % 3 == 0))
            t += timedelta(seconds=10)
    return points, doses


def test_wearing_off_and_a_change_are_found_from_the_numbers():
    before, doses_b = _week(TODAY - timedelta(days=13), 7, tremor_after_hours=3)  # tremor from 3 h after a dose
    after, doses_a = _week(TODAY - timedelta(days=6), 7, tremor_after_hours=5)    # later after the change
    s = visit.build("p", before + after, doses_b + doses_a, [], illustrative=False, days=14,
                    change_date=TODAY - timedelta(days=6), today=TODAY)
    assert s.period.days_with_readings == 14 and s.period.worn_minutes_per_day == 720
    assert 0.05 < s.period.tremor_share < 0.25 and s.period.median_hz == 5.0
    early = [b.tremor_share for b in s.after_dose[:4]]
    assert all(x == 0 for x in early) and max(b.tremor_share or 0 for b in s.after_dose[6:]) > 0.2
    assert any("more frequent later after a dose" in f and "wearing-off" in f for f in s.findings)
    assert s.before.tremor_share > s.after.tremor_share and s.change_in_tremor_share < -0.15
    assert any("less tremor time" in f for f in s.findings)
    assert any("lower bound" in c for c in s.caveats) and any("not calibrated" in c for c in s.caveats)
    assert not any("caused" in f.replace("not proof", "") for f in s.findings)


def test_thin_days_and_no_doses_are_said_plainly():
    points = [_pt(datetime(2026, 11, 30, 9, tzinfo=UTC) + timedelta(seconds=10 * i), True) for i in range(30)]  # 5 min
    s = visit.build("p", points, [], [], illustrative=True, days=7, today=TODAY)
    assert s.period.days_with_readings == 0 and s.findings[0].startswith("No day in the last 7 days")
    s = visit.build("p", _week(TODAY - timedelta(days=2), 3, 3)[0], [], [], illustrative=False, days=7, today=TODAY)
    assert any("No doses were logged" in f for f in s.findings)


def test_the_doctor_gets_the_summary_and_three_signed_files():
    dr = _shared("vs-file")
    pts, doses = _week(datetime.now(UTC).date() - timedelta(days=3), 3, tremor_after_hours=3)
    for p in pts[::30]:
        main.store.add_score("vs-file", p.at, p.result)
    for d in doses:
        main.store.add_dose("vs-file", d)
    s = client.get("/v2/doctor/patients/vs-file/visit-summary", params={"days": 7}, headers=dr).json()
    assert s["period"]["days_with_readings"] >= 0 and len(s["days"]) == 7 and len(s["by_hour"]) == 24 and s["caveats"]

    pdf = client.post("/v2/doctor/patients/vs-file/visit-export", params={"format": "pdf", "days": 7}, headers=dr)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and pdf.content.count(b"/Type /Page\n") <= 1
    digest = pdf.headers["X-Report-Digest"]
    assert digest == hashlib.sha256(pdf.content).hexdigest()
    assert client.get(f"/v1/verify/{digest}").json()["valid"] is True

    html = client.post("/v2/doctor/patients/vs-file/visit-export", params={"format": "html", "days": 7}, headers=dr)
    assert html.headers["content-type"].startswith("text/html") and b"Kineon visit summary" in html.content
    assert b"Tracking report, not a diagnosis." in html.content and b"lower bound" in html.content
    csv = client.post("/v2/doctor/patients/vs-file/visit-export", params={"format": "csv", "days": 7}, headers=dr).text
    assert csv.startswith("# Kineon daily tremor totals") and "tremor_share_of_judged" in csv and len(csv.splitlines()) == 10

    other = _shared("vs-other")
    assert client.get("/v2/doctor/patients/vs-file/visit-summary", headers=other).status_code == 403
    assert client.post("/v2/doctor/patients/vs-file/visit-export", params={"format": "pdf"}, headers=other).status_code == 403
