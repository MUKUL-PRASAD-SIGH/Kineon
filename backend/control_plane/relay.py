"""Single-worker relay. Frames are forwarded directly to a connected peer."""
import asyncio
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import logging
import time
from uuid import UUID, uuid4

from fastapi import HTTPException, WebSocket
from sqlalchemy import tuple_, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from . import db
from .auth import OIDC
from .fixtures import FIXTURE_DIGESTS
from .routes import device, digest

MAX_FRAME = 65_536
HEADER_SIZE = 33
MAX_CONNECTIONS = 256
WRITE_TIMEOUT = 0.25
RECEIPT_TIMEOUT = 5
RECEIPT = 4
KINDS = {1: "guardian_file", 2: "guardian_measurement", 3: "hospital_snapshot"}
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    kind: int
    grant_id: UUID
    message_id: UUID
    payload: bytes

    @classmethod
    def parse(cls, data: bytes):
        return cls(data[0], UUID(bytes=data[1:17]), UUID(bytes=data[17:33]), data[33:])

    def encode(self) -> bytes:
        return bytes([self.kind]) + self.grant_id.bytes + self.message_id.bytes + self.payload


@dataclass
class Connection:
    socket: WebSocket
    device_id: UUID
    expires_at: int
    session_id: UUID = field(default_factory=uuid4)
    writer: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def expired(self) -> bool:
        return self.expires_at <= time.time()

    async def send(self, *, data: bytes | None = None, status: dict | None = None) -> None:
        async with asyncio.timeout(WRITE_TIMEOUT):
            async with self.writer:
                if data is not None:
                    await self.socket.send_bytes(data)
                else:
                    await self.socket.send_json(status)

    async def close(self, code: int) -> None:
        try:
            async with asyncio.timeout(WRITE_TIMEOUT):
                async with self.writer:
                    await self.socket.close(code)
        except (TimeoutError, RuntimeError, OSError, WebSocketDisconnect):
            pass


class Relay:
    def __init__(self, sessions, oidc: OIDC):
        self.sessions = sessions
        self.oidc = oidc
        self.connections: dict[UUID, Connection] = {}
        self.gate = asyncio.Lock()

    async def revoke(self, change):
        async with self.gate:
            result, peers = await run_in_threadpool(self._revoke, change)
            for peer in peers:
                del self.connections[peer.device_id]
            await asyncio.gather(*(peer.close(4403) for peer in peers))
            return result

    def _revoke(self, change):
        with self.sessions.begin() as session:
            result, ids = change(session)
            peers = [self.connections[key] for key in ids if key in self.connections]
            self._record_disconnect(session, peers, "grant_revoked")
            return result, peers

    def recover_connections(self) -> None:
        """An open row left by the previous worker belongs to a lost socket."""
        with self.sessions.begin() as session:
            session.execute(
                update(db.RelayConnection).where(db.RelayConnection.disconnected_at.is_(None))
                .values(disconnected_at=db.now(), disconnect_reason="relay_restarted")
            )

    def _record_connect(self, peer: Connection) -> None:
        with self.sessions.begin() as session:
            session.merge(db.RelayConnection(
                device_id=peer.device_id, session_id=peer.session_id, connected_at=db.now(),
                disconnected_at=None, disconnect_reason=None,
            ))

    @staticmethod
    def _record_disconnect(session: Session, peers: list[Connection], reason: str) -> None:
        if not peers:
            return
        row = db.RelayConnection
        session.execute(
            update(row).where(
                row.disconnected_at.is_(None),
                tuple_(row.device_id, row.session_id).in_([(peer.device_id, peer.session_id) for peer in peers]),
            ).values(disconnected_at=db.now(), disconnect_reason=reason)
        )

    def _finish_connection(self, peer: Connection, reason: str) -> None:
        with self.sessions.begin() as session:
            self._record_disconnect(session, [peer], reason)

    async def _disconnect(self, peer: Connection, reason: str, code: int) -> None:
        if self.connections.get(peer.device_id) is not peer:
            return
        del self.connections[peer.device_id]
        try:
            await run_in_threadpool(self._finish_connection, peer, reason)
        except SQLAlchemyError:
            logger.warning("Could not persist relay disconnect metadata")
        finally:
            await peer.close(code)

    def _authorize(self, token: str, device_id: UUID, credential: str):
        actor = self.oidc.verify(token)
        with self.sessions() as session:
            record = device(session, actor, device_id)
            if len(credential) != 43 or not credential.isascii() or not compare_digest(
                digest(credential), record.credential_digest,
            ):
                raise HTTPException(403, "invalid_device_credential")
        return actor

    async def connect(self, socket: WebSocket) -> None:
        auth = socket.headers.get("authorization", "").split()
        if len(auth) != 2 or auth[0].lower() != "bearer":
            await socket.close(4401)
            return
        try:
            device_id = UUID(socket.headers.get("x-kineon-device", ""))
            credential = socket.headers.get("x-kineon-device-credential", "")
            actor = await run_in_threadpool(self._authorize, auth[1], device_id, credential)
        except SQLAlchemyError:
            await socket.close(1013)
            return
        except (HTTPException, ValueError):
            await socket.close(4403)
            return
        peer = Connection(socket, device_id, actor.expires_at)
        reason, code = "client_disconnected", 1000

        try:
            async with self.gate:
                if device_id in self.connections or len(self.connections) >= MAX_CONNECTIONS:
                    await socket.close(4429)
                    return
                if peer.expired:
                    await socket.close(4401)
                    return
                await run_in_threadpool(self._record_connect, peer)
                self.connections[device_id] = peer
                await socket.accept()

            while self.connections.get(device_id) is peer:
                remaining = peer.expires_at - time.time()
                if remaining <= 0:
                    reason, code = "token_expired", 4401
                    break
                try:
                    event = await asyncio.wait_for(socket.receive(), timeout=remaining)
                except TimeoutError:
                    reason, code = "token_expired", 4401
                    break
                if event["type"] == "websocket.disconnect":
                    if event.get("code") == 1009:
                        reason = "frame_too_large"
                    break
                data = event.get("bytes")
                if data is None or len(data) < HEADER_SIZE:
                    await peer.send(status={"status": "invalid_frame"})
                elif len(data) > MAX_FRAME:
                    reason, code = "frame_too_large", 1009
                    break
                else:
                    frame = Frame.parse(data)
                    status = await self.forward(peer, frame, data)
                    await peer.send(status={"status": status, "message_id": str(frame.message_id)})
        except SQLAlchemyError:
            reason, code = "storage_unavailable", 1013
            if self.connections.get(device_id) is not peer:
                await peer.close(code)
        except (WebSocketDisconnect, OSError, RuntimeError, TimeoutError):
            reason, code = "transport_error", 1013
        finally:
            if self.connections.get(device_id) is peer:
                async with self.gate:
                    await self._disconnect(peer, reason, code)

    def _load_grant(self, grant_id):
        with self.sessions() as session:
            return session.get(db.Grant, grant_id)

    def _mark_forward(self, grant_id, message_id):
        with self.sessions.begin() as session:
            row = session.get(db.Grant, grant_id)
            row.last_message = message_id
            row.forwarded_at = db.now()
            row.receipt_at = None

    def _mark_receipt(self, grant_id):
        with self.sessions.begin() as session:
            row = session.get(db.Grant, grant_id)
            row.receipt_at = db.now()

    async def forward(self, peer: Connection, frame: Frame, data: bytes) -> str:
        if frame.kind == RECEIPT:
            if frame.payload:
                return "invalid_frame"
        elif frame.kind not in KINDS:
            return "invalid_frame"
        elif not compare_digest(sha256(frame.payload).hexdigest(), FIXTURE_DIGESTS[KINDS[frame.kind]]):
            return "clinical_traffic_blocked"

        # The same lock orders forwarding and receipt acceptance against committed revocations.
        if frame.kind != RECEIPT and self.gate.locked():
            return "backpressure"
        async with self.gate:
            if peer.expired or self.connections.get(peer.device_id) is not peer:
                return "forbidden"
            grant = await run_in_threadpool(self._load_grant, frame.grant_id)
            if grant is None or grant.revoked_at is not None:
                return "forbidden"
            if frame.kind == RECEIPT:
                if peer.device_id != grant.recipient_device or grant.last_message != frame.message_id:
                    return "forbidden"
                if grant.receipt_at is None:
                    await run_in_threadpool(self._mark_receipt, grant.id)
                return "receipt_recorded"
            if peer.device_id != grant.patient_device:
                return "forbidden"
            if grant.consultation_id is not None:
                if frame.kind != 3 or frame.message_id != grant.snapshot_id:
                    return "forbidden"
                if grant.forwarded_at is not None:
                    return "snapshot_already_forwarded"
            elif frame.kind not in {1, 2}:
                return "forbidden"
            elif grant.last_message == frame.message_id:
                return "duplicate"
            recipient = self.connections.get(grant.recipient_device)
            if recipient is None or recipient.expired:
                return "recipient_unavailable"
            if (grant.forwarded_at is not None and grant.receipt_at is None
                    and db.now() - grant.forwarded_at < RECEIPT_TIMEOUT):
                return "backpressure"
            # Reserve before transmission so an uncertain write cannot re-send a consultation.
            await run_in_threadpool(self._mark_forward, grant.id, frame.message_id)
            try:
                if recipient.expired:
                    return "delivery_unknown"
                await recipient.send(data=data)
            except (WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
                await self._disconnect(recipient, "delivery_failed", 1013)
                return "delivery_unknown"
            return "forwarded"
