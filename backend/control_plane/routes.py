from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import db, schemas as s
from .auth import OIDC, Principal, reject

INVITE_TTL = 300


def digest(token: str) -> str:
    return sha256(token.encode("ascii")).hexdigest()


def one(session: Session, model, key, *, lock: bool = False):
    item = session.get(model, key, with_for_update=lock)
    if item is None:
        reject(404, "resource_not_found")
    return item


def identity(session: Session, actor: Principal, *, lock: bool = False) -> db.Identity:
    record = one(session, db.Identity, actor.subject, lock=lock)
    if (record.role, record.organization) != (actor.role, actor.organization):
        reject(403, "identity_binding_changed")
    return record


def device(session: Session, actor: Principal, device_id: UUID) -> db.Device:
    identity(session, actor)
    record = one(session, db.Device, device_id)
    if record.owner != actor.subject:
        reject(404, "resource_not_found")
    return record


def audit(session: Session, actor: Principal, action: str, resource_id: UUID | None = None) -> None:
    session.add(db.Audit(actor=actor.subject, action=action, resource_id=resource_id))


def notify(session: Session, device_id: UUID, event: str) -> None:
    registered = session.scalar(select(db.Notification.id).where(db.Notification.device_id == device_id).limit(1))
    if registered is not None:
        session.info.setdefault("notifications", []).append((device_id, event))


def issue(session: Session, actor: Principal, row, token: str, action: str) -> s.Invitation:
    session.add(row)
    session.flush()
    audit(session, actor, action, row.id)
    return s.Invitation(id=row.id, state=row.state, token=token, expires_at=row.expires_at)


def check_claim(row) -> None:
    if row.state != "issued":
        reject(409, "token_already_used")
    if row.expires_at <= db.now():
        reject(410, "token_expired")


def check_approval(row) -> None:
    if row.state != "claimed":
        reject(409, "approval_not_pending")
    if row.expires_at <= db.now():
        reject(410, "token_expired")


def pairing_view(session: Session, row: db.Pairing) -> s.PairingView:
    state = row.state
    if state == "approved":
        grant = session.scalar(select(db.Grant).where(db.Grant.pairing_id == row.id))
        if grant.revoked_at is not None:
            state = "revoked"
    else:
        eligibility = session.get(db.Eligibility, (row.patient, row.guardian))
        if not eligibility.enabled or eligibility.revision != row.eligibility_revision:
            state = "revoked"
        elif row.expires_at <= db.now():
            state = "expired"
    return s.PairingView(
        id=row.id, state=state, guardian=row.guardian,
        patient_device=row.patient_device, guardian_device=row.guardian_device,
    )


def appointment_view(row: db.Appointment) -> s.AppointmentView:
    return s.AppointmentView(id=row.id, state=row.state, patient=row.patient, hospital_device=row.hospital_device)


def consultation_view(session: Session, row: db.Consultation) -> s.ConsultationView:
    hospital = session.scalar(select(db.Identity).join(db.Device).where(db.Device.id == row.hospital_device))
    state = row.state
    if state == "approved":
        grant = session.scalar(select(db.Grant).where(db.Grant.consultation_id == row.id))
        if grant.revoked_at is not None:
            state = "revoked"
    elif row.expires_at <= db.now():
        state = "expired"
    elif row.appointment_id is not None:
        appointment = one(session, db.Appointment, row.appointment_id)
        if appointment.state == "cancelled":
            state = "cancelled"
    return s.ConsultationView(
        id=row.id, state=state, mode=row.mode, patient=row.patient,
        hospital_device=row.hospital_device, appointment_id=row.appointment_id,
        hospital_organization=hospital.organization,
    )


def grant_view(row: db.Grant) -> s.GrantView:
    return s.GrantView(
        id=row.id, kind="guardian" if row.pairing_id else "consultation",
        patient_device=row.patient_device, recipient_device=row.recipient_device,
        pairing_id=row.pairing_id, consultation_id=row.consultation_id, snapshot_id=row.snapshot_id,
        revoked_at=row.revoked_at, forwarded_at=row.forwarded_at, receipt_at=row.receipt_at,
    )


def grant_devices(row: db.Grant) -> set[UUID]:
    return {row.patient_device, row.recipient_device}


def pairing_eligibility(session: Session, pairing: db.Pairing) -> db.Eligibility:
    eligibility = one(session, db.Eligibility, (pairing.patient, pairing.guardian), lock=True)
    if not eligibility.enabled or eligibility.revision != pairing.eligibility_revision:
        reject(403, "guardian_ineligible")
    return eligibility


def active_guardian(session: Session, patient: str, guardian: str):
    return session.scalar(
        select(db.Grant).join(db.Pairing).where(
            db.Pairing.patient == patient, db.Pairing.guardian == guardian,
            db.Grant.revoked_at.is_(None),
        )
    )


def confirmed_appointment(session: Session, consultation: db.Consultation) -> None:
    if consultation.appointment_id is None:
        return
    appointment = one(session, db.Appointment, consultation.appointment_id, lock=True)
    if appointment.state != "confirmed":
        reject(409, "appointment_not_confirmed")


def build_router(oidc: OIDC) -> APIRouter:
    router = APIRouter(
        prefix="/v1",
        responses={
            401: {"model": s.ErrorResponse, "description": "Missing or invalid bearer token."},
            403: {"model": s.ErrorResponse, "description": "The caller lacks the required permission."},
            422: {"model": s.ErrorResponse, "description": "Invalid request or resource binding."},
        },
    )
    authenticated = Depends(oidc.dependency())

    def transaction(request: Request):
        with request.app.state.sessions.begin() as session:
            yield session
            notifications = session.info.get("notifications", ())
        for device_id, event in notifications:
            request.app.state.notifications.notify(device_id, event)

    tx = Depends(transaction, scope="function")

    @router.post("/devices", status_code=201)
    def register_device(actor: Principal = authenticated, session: Session = tx) -> s.DeviceRegistration:
        existing = session.get(db.Identity, actor.subject)
        if existing is None:
            session.add(db.Identity(subject=actor.subject, role=actor.role, organization=actor.organization))
            session.flush()
        else:
            identity(session, actor)
        credential = token_urlsafe(32)
        row = db.Device(owner=actor.subject, credential_digest=digest(credential))
        session.add(row)
        session.flush()
        audit(session, actor, "device_registered", row.id)
        return s.DeviceRegistration(id=row.id, credential=credential)

    @router.get("/devices")
    def list_devices(actor: Principal = authenticated, session: Session = tx) -> list[s.DeviceView]:
        identity(session, actor)
        rows = session.scalars(select(db.Device).where(db.Device.owner == actor.subject))
        return [s.DeviceView(id=row.id) for row in rows]

    @router.get("/guardians/eligibility")
    def list_eligibility(actor: Principal = authenticated, session: Session = tx) -> list[s.EligibilityView]:
        actor.require("patient")
        identity(session, actor)
        rows = session.scalars(select(db.Eligibility).where(db.Eligibility.patient == actor.subject))
        return [s.EligibilityView(guardian=row.guardian, enabled=row.enabled) for row in rows]

    @router.put("/guardians/eligibility/{guardian}")
    async def set_eligibility(
        guardian: s.Subject, body: s.EligibilityChange, request: Request,
        actor: Principal = authenticated,
    ) -> s.EligibilityView:
        actor.require("patient")
        if guardian == actor.subject:
            reject(422, "invalid_guardian")

        def change(session: Session):
            identity(session, actor, lock=True)
            row = session.get(db.Eligibility, (actor.subject, guardian), with_for_update=True)
            disconnected = set()
            if row is None:
                session.add(db.Eligibility(patient=actor.subject, guardian=guardian, enabled=body.enabled))
                audit(session, actor, "eligibility_updated")
            elif row.enabled != body.enabled:
                row.enabled = body.enabled
                audit(session, actor, "eligibility_updated")
                if not row.enabled:
                    row.revision += 1
                    grant = active_guardian(session, actor.subject, guardian)
                    if grant is not None:
                        grant.revoked_at = db.now()
                        audit(session, actor, "grant_revoked", grant.id)
                        disconnected = grant_devices(grant)
            return s.EligibilityView(guardian=guardian, enabled=body.enabled), disconnected

        return await request.app.state.relay.revoke(change)

    @router.post("/guardian-pairings", status_code=201)
    def create_pairing(
        body: s.PairingCreate, actor: Principal = authenticated, session: Session = tx,
    ) -> s.Invitation:
        actor.require("patient")
        device(session, actor, body.device_id)
        eligibility = session.get(db.Eligibility, (actor.subject, body.guardian), with_for_update=True)
        if not eligibility or not eligibility.enabled:
            reject(403, "guardian_ineligible")
        if active_guardian(session, actor.subject, body.guardian):
            reject(409, "guardian_already_linked")
        token = token_urlsafe(32)
        return issue(session, actor, db.Pairing(
            patient=actor.subject, guardian=body.guardian, patient_device=body.device_id,
            eligibility_revision=eligibility.revision, token_digest=digest(token),
            expires_at=db.now() + INVITE_TTL, state="issued",
        ), token, "pairing_issued")

    @router.post("/guardian-pairings/claim")
    def claim_pairing(body: s.Claim, actor: Principal = authenticated, session: Session = tx) -> s.PairingView:
        actor.require("guardian")
        device(session, actor, body.device_id)
        row = session.scalar(select(db.Pairing).where(db.Pairing.token_digest == digest(body.token)))
        if row is None or row.guardian != actor.subject:
            reject(404, "resource_not_found")
        pairing_eligibility(session, row)
        session.refresh(row, with_for_update=True)
        check_claim(row)
        row.guardian_device, row.state = body.device_id, "claimed"
        audit(session, actor, "pairing_claimed", row.id)
        notify(session, row.patient_device, "pairing_claimed")
        return pairing_view(session, row)

    @router.get("/guardian-pairings/{pairing_id}")
    def get_pairing(pairing_id: UUID, actor: Principal = authenticated, session: Session = tx) -> s.PairingView:
        actor.require("patient", "guardian")
        identity(session, actor)
        row = one(session, db.Pairing, pairing_id)
        if actor.subject != row.patient and (actor.subject != row.guardian or row.guardian_device is None):
            reject(404, "resource_not_found")
        return pairing_view(session, row)

    @router.post("/guardian-pairings/{pairing_id}/approve", status_code=201)
    def approve_pairing(pairing_id: UUID, actor: Principal = authenticated, session: Session = tx) -> s.GrantView:
        actor.require("patient")
        identity(session, actor)
        row = one(session, db.Pairing, pairing_id)
        if row.patient != actor.subject:
            reject(404, "resource_not_found")
        pairing_eligibility(session, row)
        session.refresh(row, with_for_update=True)
        check_approval(row)
        if active_guardian(session, row.patient, row.guardian):
            reject(409, "guardian_already_linked")
        row.state = "approved"
        grant = db.Grant(patient_device=row.patient_device, recipient_device=row.guardian_device, pairing_id=row.id)
        session.add(grant)
        session.flush()
        audit(session, actor, "pairing_approved", grant.id)
        notify(session, row.guardian_device, "pairing_approved")
        return grant_view(grant)

    @router.post("/appointments", status_code=201)
    def create_appointment(
        body: s.AppointmentCreate, actor: Principal = authenticated, session: Session = tx,
    ) -> s.AppointmentView:
        actor.require("hospital")
        device(session, actor, body.device_id)
        row = db.Appointment(hospital_device=body.device_id, patient=body.patient, state="proposed")
        session.add(row)
        session.flush()
        audit(session, actor, "appointment_created", row.id)
        return appointment_view(row)

    def patient_or_hospital(session: Session, actor: Principal, row):
        actor.require("patient", "hospital")
        identity(session, actor)
        hospital_device = one(session, db.Device, row.hospital_device)
        if actor.subject not in {row.patient, hospital_device.owner}:
            reject(404, "resource_not_found")

    @router.get("/appointments")
    def list_appointments(actor: Principal = authenticated, session: Session = tx) -> list[s.AppointmentView]:
        actor.require("patient", "hospital")
        identity(session, actor)
        query = select(db.Appointment).join(db.Device)
        if actor.role == "patient":
            query = query.where(db.Appointment.patient == actor.subject)
        else:
            query = query.where(db.Device.owner == actor.subject)
        return [appointment_view(row) for row in session.scalars(query)]

    @router.post("/appointments/{appointment_id}/confirm")
    def confirm_appointment(
        appointment_id: UUID, actor: Principal = authenticated, session: Session = tx,
    ) -> s.AppointmentView:
        actor.require("patient")
        identity(session, actor)
        row = one(session, db.Appointment, appointment_id, lock=True)
        if row.patient != actor.subject:
            reject(404, "resource_not_found")
        if row.state == "proposed":
            row.state = "confirmed"
            audit(session, actor, "appointment_confirmed", row.id)
        elif row.state != "confirmed":
            reject(409, "appointment_closed")
        return appointment_view(row)

    @router.post("/appointments/{appointment_id}/cancel")
    def cancel_appointment(
        appointment_id: UUID, actor: Principal = authenticated, session: Session = tx,
    ) -> s.AppointmentView:
        row = one(session, db.Appointment, appointment_id, lock=True)
        patient_or_hospital(session, actor, row)
        if row.state == "completed":
            reject(409, "appointment_closed")
        if row.state != "cancelled":
            row.state = "cancelled"
            audit(session, actor, "appointment_cancelled", row.id)
        return appointment_view(row)

    @router.post("/consultations", status_code=201)
    def create_consultation(
        body: s.ConsultationCreate, actor: Principal = authenticated, session: Session = tx,
    ) -> s.Invitation:
        actor.require("hospital")
        device(session, actor, body.device_id)
        if (body.mode == "remote") != (body.appointment_id is not None):
            reject(422, "appointment_binding_required")
        token = token_urlsafe(32)
        if body.appointment_id:
            appointment = one(session, db.Appointment, body.appointment_id, lock=True)
            if (appointment.patient, appointment.hospital_device) != (body.patient, body.device_id):
                reject(404, "resource_not_found")
            if appointment.state != "confirmed":
                reject(409, "appointment_not_confirmed")
            existing = session.scalar(select(db.Consultation.id).where(
                db.Consultation.appointment_id == appointment.id, db.Consultation.expires_at > db.now(),
            ).limit(1))
            if existing is not None:
                reject(409, "appointment_already_invited")
        return issue(session, actor, db.Consultation(
            patient=body.patient, hospital_device=body.device_id, mode=body.mode,
            appointment_id=body.appointment_id, token_digest=digest(token),
            expires_at=db.now() + INVITE_TTL, state="issued",
        ), token, "consultation_issued")

    @router.post("/consultations/claim")
    def claim_consultation(
        body: s.Claim, actor: Principal = authenticated, session: Session = tx,
    ) -> s.ConsultationView:
        actor.require("patient")
        device(session, actor, body.device_id)
        row = session.scalar(select(db.Consultation).where(
            db.Consultation.token_digest == digest(body.token), db.Consultation.patient == actor.subject,
        ).with_for_update())
        if row is None:
            reject(404, "resource_not_found")
        check_claim(row)
        confirmed_appointment(session, row)
        row.state, row.patient_device = "claimed", body.device_id
        audit(session, actor, "consultation_claimed", row.id)
        return consultation_view(session, row)

    @router.get("/consultations/{consultation_id}")
    def get_consultation(
        consultation_id: UUID, actor: Principal = authenticated, session: Session = tx,
    ) -> s.ConsultationView:
        row = one(session, db.Consultation, consultation_id)
        patient_or_hospital(session, actor, row)
        return consultation_view(session, row)

    @router.post("/consultations/{consultation_id}/approve", status_code=201)
    def approve_consultation(
        consultation_id: UUID, body: s.ConsultationApprove,
        actor: Principal = authenticated, session: Session = tx,
    ) -> s.GrantView:
        actor.require("patient")
        identity(session, actor)
        row = one(session, db.Consultation, consultation_id, lock=True)
        if row.patient != actor.subject:
            reject(404, "resource_not_found")
        check_approval(row)
        confirmed_appointment(session, row)
        if row.appointment_id is not None:
            appointment = one(session, db.Appointment, row.appointment_id, lock=True)
            appointment.state = "completed"
        row.state = "approved"
        grant = db.Grant(
            patient_device=row.patient_device, recipient_device=row.hospital_device,
            consultation_id=row.id, snapshot_id=body.snapshot_id,
        )
        session.add(grant)
        session.flush()
        audit(session, actor, "consultation_approved", grant.id)
        notify(session, row.hospital_device, "consultation_approved")
        return grant_view(grant)

    @router.get("/grants")
    def list_grants(actor: Principal = authenticated, session: Session = tx) -> list[s.GrantView]:
        identity(session, actor)
        devices = select(db.Device.id).where(db.Device.owner == actor.subject)
        rows = session.scalars(select(db.Grant).where(or_(
            db.Grant.patient_device.in_(devices), db.Grant.recipient_device.in_(devices),
        )))
        return [grant_view(row) for row in rows]

    @router.post("/grants/{grant_id}/revoke")
    async def revoke_grant(grant_id: UUID, request: Request, actor: Principal = authenticated) -> s.GrantView:
        actor.require("patient")
        def change(session: Session):
            row = one(session, db.Grant, grant_id, lock=True)
            device(session, actor, row.patient_device)
            disconnected = set()
            if row.revoked_at is None:
                row.revoked_at = db.now()
                audit(session, actor, "grant_revoked", row.id)
                disconnected = grant_devices(row)
            return grant_view(row), disconnected

        return await request.app.state.relay.revoke(change)

    @router.post("/notification-tokens", status_code=201)
    def register_notification_token(
        body: s.NotificationCreate, actor: Principal = authenticated, session: Session = tx,
    ) -> s.DeviceView:
        device(session, actor, body.device_id)
        fingerprint = digest(body.token)
        row = session.scalar(select(db.Notification).where(db.Notification.token_digest == fingerprint))
        if row is not None:
            if row.device_id != body.device_id:
                reject(409, "token_in_use")
        else:
            row = db.Notification(device_id=body.device_id, token_digest=fingerprint)
            session.add(row)
            session.flush()
            audit(session, actor, "notification_registered", row.id)
        return s.DeviceView(id=row.id)

    @router.delete("/notification-tokens/{registration_id}", status_code=204)
    def delete_notification_token(
        registration_id: UUID, actor: Principal = authenticated, session: Session = tx,
    ) -> None:
        row = one(session, db.Notification, registration_id, lock=True)
        device(session, actor, row.device_id)
        session.delete(row)
        audit(session, actor, "notification_removed", row.id)

    return router
