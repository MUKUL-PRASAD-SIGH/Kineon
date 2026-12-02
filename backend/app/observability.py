"""Rolling HTTP metrics for the TremorTrack API process."""

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from threading import Lock
from time import monotonic

from pydantic import BaseModel
from starlette.types import ASGIApp, Message, Receive, Scope, Send

METRICS_PATH = "/v2/observability/snapshot"
WINDOW_SECONDS = 60
BUCKET_SECONDS = 5
RECENT_REQUESTS = 12
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


class RequestActivity(BaseModel):
    at: datetime
    method: str
    route: str
    status: int
    latency_ms: float


class TrafficBucket(BaseModel):
    requests: int = 0
    errors: int = 0


class ObservabilitySnapshot(BaseModel):
    at: datetime
    window_seconds: int
    bucket_seconds: int
    requests: int
    errors: int
    error_rate: float
    average_ms: float | None
    p95_ms: float | None
    active_users: int
    traffic: list[TrafficBucket]
    recent: list[RequestActivity]


@dataclass(slots=True)
class Sample:
    completed: float
    activity: RequestActivity
    account_id: str | None


class RequestMetrics:
    def __init__(self):
        self._samples: deque[Sample] = deque()
        self._lock = Lock()

    def _expire(self, now: float) -> None:
        while self._samples and self._samples[0].completed <= now - WINDOW_SECONDS:
            self._samples.popleft()

    def record(self, started: float, method: str, route: str, status: int, account_id: str | None) -> None:
        with self._lock:
            now = monotonic()
            self._expire(now)
            activity = RequestActivity(
                at=datetime.now(UTC), method=method, route=route, status=status,
                latency_ms=(now - started) * 1000,
            )
            self._samples.append(Sample(now, activity, account_id))

    def snapshot(self) -> ObservabilitySnapshot:
        with self._lock:
            now = monotonic()
            at = datetime.now(UTC)
            self._expire(now)
            samples = list(self._samples)

        traffic = [TrafficBucket() for _ in range(WINDOW_SECONDS // BUCKET_SECONDS)]
        latencies = []
        users = set()
        for sample in samples:
            bucket = traffic[len(traffic) - 1 - int((now - sample.completed) / BUCKET_SECONDS)]
            bucket.requests += 1
            bucket.errors += sample.activity.status >= 400
            latencies.append(sample.activity.latency_ms)
            if sample.account_id is not None:
                users.add(sample.account_id)

        requests = len(samples)
        errors = sum(bucket.errors for bucket in traffic)
        latencies.sort()
        return ObservabilitySnapshot(
            at=at, window_seconds=WINDOW_SECONDS, bucket_seconds=BUCKET_SECONDS,
            requests=requests, errors=errors, error_rate=errors / requests if requests else 0,
            average_ms=round(sum(latencies) / requests, 2) if requests else None,
            p95_ms=round(latencies[ceil(requests * 0.95) - 1], 2) if requests else None,
            active_users=len(users), traffic=traffic,
            recent=[sample.activity for sample in reversed(samples[-RECENT_REQUESTS:])],
        )


class ObserveRequests:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(("/v1/", "/v2/")):
            await self.app(scope, receive, send)
            return
        if scope["path"].rstrip("/") == METRICS_PATH:
            await self.app(scope, receive, send)
            return

        started = monotonic()
        status = 500
        recorded = False

        def record():
            nonlocal recorded
            route = getattr(scope.get("route"), "path", "Unmatched route")
            method = scope["method"] if scope["method"] in HTTP_METHODS else "OTHER"
            account_id = scope.get("state", {}).get("observability_account_id")
            scope["app"].state.request_metrics.record(started, method, route, status, account_id)
            recorded = True

        async def observe_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                record()

        try:
            await self.app(scope, receive, observe_send)
        except Exception:
            if not recorded:
                status = 500
                record()
            raise
