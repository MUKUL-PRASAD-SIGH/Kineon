"""The control plane persists identifiers and lifecycle state only."""
from datetime import UTC, datetime
import os
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, Uuid, create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

ID = Annotated[UUID, mapped_column(Uuid, primary_key=True, default=uuid4)]
Subject = Annotated[str, mapped_column(String(255))]
State = Annotated[str, mapped_column(String(24))]
Timestamp = Annotated[int, mapped_column(BigInteger)]
Digest = Annotated[str, mapped_column(String(64))]


def now() -> int:
    return int(datetime.now(UTC).timestamp())


class Base(DeclarativeBase):
    pass


class Identity(Base):
    __tablename__ = "identities"

    subject: Mapped[Subject] = mapped_column(primary_key=True)
    role: Mapped[State]
    organization: Mapped[Subject | None]


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[ID]
    owner: Mapped[Subject] = mapped_column(ForeignKey("identities.subject"), index=True)
    credential_digest: Mapped[Digest]


class RelayConnection(Base):
    __tablename__ = "relay_connections"
    __table_args__ = (
        CheckConstraint(
            "(disconnected_at IS NULL AND disconnect_reason IS NULL) OR "
            "(disconnected_at IS NOT NULL AND disconnect_reason IS NOT NULL)",
            name="relay_disconnect_metadata",
        ),
    )

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    connected_at: Mapped[Timestamp]
    disconnected_at: Mapped[Timestamp | None]
    disconnect_reason: Mapped[State | None]


class Eligibility(Base):
    __tablename__ = "guardian_eligibility"

    patient: Mapped[Subject] = mapped_column(ForeignKey("identities.subject"), primary_key=True)
    guardian: Mapped[Subject] = mapped_column(primary_key=True)
    enabled: Mapped[bool]
    revision: Mapped[int] = mapped_column(default=0)


class Pairing(Base):
    __tablename__ = "guardian_pairings"

    id: Mapped[ID]
    patient_device: Mapped[UUID] = mapped_column(ForeignKey("devices.id"))
    patient: Mapped[Subject] = mapped_column(ForeignKey("identities.subject"))
    guardian: Mapped[Subject]
    guardian_device: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id"))
    eligibility_revision: Mapped[int]
    token_digest: Mapped[Digest] = mapped_column(unique=True)
    expires_at: Mapped[Timestamp]
    state: Mapped[State]


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[ID]
    hospital_device: Mapped[UUID] = mapped_column(ForeignKey("devices.id"))
    patient: Mapped[Subject]
    state: Mapped[State]


class Consultation(Base):
    __tablename__ = "consultations"

    id: Mapped[ID]
    mode: Mapped[State]
    hospital_device: Mapped[UUID] = mapped_column(ForeignKey("devices.id"))
    patient: Mapped[Subject]
    patient_device: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id"))
    appointment_id: Mapped[UUID | None] = mapped_column(ForeignKey("appointments.id"), index=True)
    token_digest: Mapped[Digest] = mapped_column(unique=True)
    expires_at: Mapped[Timestamp]
    state: Mapped[State]


class Grant(Base):
    __tablename__ = "grants"
    __table_args__ = (
        CheckConstraint(
            "(pairing_id IS NOT NULL AND consultation_id IS NULL AND snapshot_id IS NULL) OR "
            "(pairing_id IS NULL AND consultation_id IS NOT NULL AND snapshot_id IS NOT NULL)",
            name="grant_source",
        ),
    )

    id: Mapped[ID]
    patient_device: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    recipient_device: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    pairing_id: Mapped[UUID | None] = mapped_column(ForeignKey("guardian_pairings.id"), unique=True)
    consultation_id: Mapped[UUID | None] = mapped_column(ForeignKey("consultations.id"), unique=True)
    snapshot_id: Mapped[UUID | None]
    revoked_at: Mapped[Timestamp | None]
    receipt_at: Mapped[Timestamp | None]
    forwarded_at: Mapped[Timestamp | None]
    last_message: Mapped[UUID | None]


class Notification(Base):
    __tablename__ = "notification_registrations"

    id: Mapped[ID]
    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    token_digest: Mapped[Digest] = mapped_column(unique=True)


class Audit(Base):
    __tablename__ = "audit_events"

    id: Mapped[ID]
    actor: Mapped[Subject] = mapped_column(ForeignKey("identities.subject"))
    action: Mapped[State]
    resource_id: Mapped[UUID | None]
    occurred_at: Mapped[Timestamp] = mapped_column(default=now)


def configured_url() -> URL:
    url = make_url(os.environ["CONTROL_DATABASE_URL"])
    password_file = os.environ.get("CONTROL_DATABASE_PASSWORD_FILE")
    if password_file:
        url = url.set(password=Path(password_file).read_text().rstrip("\n"))
    return url


def database(url: str | URL, *, test: bool = False):
    if not test and make_url(url).drivername != "postgresql+psycopg":
        raise ValueError("CONTROL_DATABASE_URL must use PostgreSQL with psycopg")
    options = {}
    if url == "sqlite://":
        options = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    engine = create_engine(url, hide_parameters=True, pool_pre_ping=True, **options)
    if test and engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def sqlite_constraints(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine, sessionmaker(engine, expire_on_commit=False)
