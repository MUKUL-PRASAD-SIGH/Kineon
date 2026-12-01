"""Deployment entry point. Imports only the metadata control plane."""
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from . import db
from .auth import OIDC
from .relay import Relay
from .routes import build_router
from .schemas import ErrorResponse, Health

MAX_REQUEST = 4096


class MockNotifications:
    def notify(self, device_id: UUID, event: str) -> None:
        """No external provider is configured. Simulators can inject a recorder."""


def error(status: int, code: str) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse({"error": {"code": code}}, status_code=status, headers=headers)


class RequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def receive_bounded():
            nonlocal size
            event = await receive()
            size += len(event.get("body", b""))
            if size > MAX_REQUEST:
                raise HTTPException(413, "request_too_large")
            return event

        async def send_private(event):
            if event["type"] == "http.response.start":
                headers = [(key, value) for key, value in event["headers"] if key != b"cache-control"]
                event["headers"] = headers + [(b"cache-control", b"no-store")]
            await send(event)

        size = 0
        await self.app(scope, receive_bounded, send_private)


def create_app(
    *, oidc: OIDC | None = None, database_url: str | None = None,
    testing: bool = False, notifications: MockNotifications | None = None,
) -> FastAPI:
    oidc = oidc or OIDC.from_env()
    engine, sessions = db.database(database_url or db.configured_url(), test=testing)
    relay = Relay(sessions, oidc)

    @asynccontextmanager
    async def lifespan(app):
        try:
            await run_in_threadpool(relay.recover_connections)
            yield
        finally:
            engine.dispose()

    app = build_app(oidc, lifespan=lifespan)
    app.state.sessions = sessions
    app.state.relay = relay
    app.state.notifications = notifications or MockNotifications()
    return app


def build_app(oidc: OIDC, *, lifespan=None) -> FastAPI:
    """Declare the API independently of database configuration and connections."""
    app = FastAPI(title="Kineon Control Plane", version="1.0.0", lifespan=lifespan)
    app.add_middleware(RequestLimits)
    app.include_router(build_router(oidc))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = {404: "resource_not_found", 405: "method_not_allowed"}.get(exc.status_code, "request_failed")
        if isinstance(exc.detail, str) and exc.detail.isascii() and exc.detail.replace("_", "").isalnum():
            code = exc.detail
        return error(exc.status_code, code)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        return error(422, "invalid_request")

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exc: IntegrityError):
        return error(409, "state_conflict")

    @app.exception_handler(SQLAlchemyError)
    async def unavailable(request: Request, exc: SQLAlchemyError):
        return error(503, "storage_unavailable")

    @app.get("/health/live")
    def live() -> Health:
        return Health(status="ok")

    @app.get("/health/ready", responses={503: {"model": ErrorResponse}})
    def ready(request: Request) -> Health:
        with request.app.state.sessions() as session:
            session.execute(select(db.Grant.id).limit(1))
            session.execute(select(db.RelayConnection.device_id).limit(1))
        return Health(status="ok")

    @app.websocket("/v1/relay")
    async def relay(socket: WebSocket):
        await socket.app.state.relay.connect(socket)

    return app
