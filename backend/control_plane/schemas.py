from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints


def printable_subject(value: str) -> str:
    if not value.isprintable():
        raise ValueError("invalid subject")
    return value


Subject = Annotated[str, StringConstraints(min_length=1, max_length=255), AfterValidator(printable_subject)]
Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EligibilityChange(Input):
    enabled: bool


class PairingCreate(Input):
    guardian: Subject
    device_id: UUID


class Claim(Input):
    token: Token
    device_id: UUID


class AppointmentCreate(Input):
    patient: Subject
    device_id: UUID


class ConsultationCreate(Input):
    mode: Literal["physical", "remote"]
    patient: Subject
    device_id: UUID
    appointment_id: UUID | None = None


class ConsultationApprove(Input):
    snapshot_id: UUID


class NotificationCreate(Input):
    device_id: UUID
    token: Token


class DeviceView(BaseModel):
    id: UUID


class DeviceRegistration(DeviceView):
    credential: Token


class EligibilityView(BaseModel):
    guardian: Subject
    enabled: bool


class Resource(BaseModel):
    id: UUID
    state: str


class PairingView(Resource):
    guardian: Subject
    patient_device: UUID
    guardian_device: UUID | None


class AppointmentView(Resource):
    patient: Subject
    hospital_device: UUID


class ConsultationView(Resource):
    mode: Literal["physical", "remote"]
    patient: Subject
    hospital_device: UUID
    hospital_organization: Subject
    appointment_id: UUID | None


class Invitation(Resource):
    token: Token
    expires_at: int


class GrantView(BaseModel):
    id: UUID
    kind: Literal["guardian", "consultation"]
    patient_device: UUID
    recipient_device: UUID
    pairing_id: UUID | None
    consultation_id: UUID | None
    snapshot_id: UUID | None
    revoked_at: int | None
    forwarded_at: int | None
    receipt_at: int | None


class Health(BaseModel):
    status: Literal["ok"]


class ErrorCode(BaseModel):
    code: str


class ErrorResponse(BaseModel):
    error: ErrorCode
