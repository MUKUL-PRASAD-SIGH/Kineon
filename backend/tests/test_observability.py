import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main, observability


@pytest.fixture
def client():
    previous = main.app.state.request_metrics
    main.app.state.request_metrics = observability.RequestMetrics()
    try:
        yield TestClient(main.app)
    finally:
        main.app.state.request_metrics = previous


def test_live_snapshot_uses_real_api_responses(client, monkeypatch):
    metrics = observability.METRICS_PATH
    key = {"X-Observability-Key": "observability-test-key"}
    monkeypatch.delenv("KINEON_OBSERVABILITY_KEY", raising=False)
    assert client.get(metrics, headers=key).status_code == 503
    monkeypatch.setenv("KINEON_OBSERVABILITY_KEY", "observability-test-key")
    assert client.get(metrics).status_code == 401
    assert client.get(metrics, headers=key).json()["requests"] == 0

    pid = "observability-private-id"
    email = "observability@example.com"
    account = {"email": email, "password": "correct-horse", "role": "patient", "patient_id": pid}
    joined = client.post("/v2/auth/register", json=account)
    assert joined.status_code == 201
    token = joined.json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/v2/auth/me", headers=auth).status_code == 200
    assert client.post(f"/v2/patients/{pid}/guardian-invites?hidden=secret", headers=auth).status_code == 201
    assert client.get(f"/v2/patients/{pid}/guardians", headers=auth).status_code == 200
    assert client.post("/v2/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401

    result = client.get(metrics, headers=key)
    assert result.headers["Cache-Control"] == "no-store"
    snapshot = result.json()
    assert snapshot["requests"] == 5
    assert snapshot["errors"] == 1
    assert snapshot["error_rate"] == 0.2
    assert snapshot["average_ms"] > 0
    assert snapshot["p95_ms"] >= snapshot["average_ms"]
    assert snapshot["active_users"] == 1
    assert sum(bucket["requests"] for bucket in snapshot["traffic"]) == 5
    assert sum(bucket["errors"] for bucket in snapshot["traffic"]) == 1
    assert [event["status"] for event in snapshot["recent"]] == [401, 200, 201, 200, 201]
    assert snapshot["recent"][2]["route"] == "/v2/patients/{pid}/guardian-invites"
    for private in (pid, email, token, "hidden=secret", key["X-Observability-Key"]):
        assert private not in result.text
    assert client.get(metrics, headers=key).json()["requests"] == 5

    assert client.get(f"/v2/unknown/{pid}").status_code == 404
    unknown = client.get(metrics, headers=key).json()["recent"][0]
    assert unknown["route"] == "Unmatched route"
    assert unknown["status"] == 404


def test_metrics_expire_and_report_nearest_rank_p95(monkeypatch):
    now = 200.0
    monkeypatch.setattr(observability, "monotonic", lambda: now)
    metrics = observability.RequestMetrics()
    for index in range(1, 21):
        duration = 300 if index == 20 else index
        metrics.record(now - duration / 1000, "GET", "/v2/example", 200, "same-account")

    snapshot = metrics.snapshot()
    assert snapshot.average_ms == pytest.approx(24.5)
    assert snapshot.p95_ms == 19
    assert snapshot.active_users == 1
    assert len(snapshot.recent) == 12
    assert snapshot.traffic[-1].requests == 20
    now += 5
    assert metrics.snapshot().traffic[-2].requests == 20
    now += 55
    expired = metrics.snapshot()
    assert expired.requests == expired.active_users == 0
    assert expired.average_ms is expired.p95_ms is None
    assert expired.recent == []


def test_unhandled_server_error_is_counted_once():
    app = FastAPI()
    app.state.request_metrics = observability.RequestMetrics()
    app.add_middleware(observability.ObserveRequests)

    @app.get("/v2/failure")
    def fail():
        raise RuntimeError("private exception text")

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/v2/failure").status_code == 500
    snapshot = app.state.request_metrics.snapshot()
    assert snapshot.requests == snapshot.errors == 1
    assert snapshot.recent[0].status == 500
    assert snapshot.recent[0].route == "/v2/failure"
