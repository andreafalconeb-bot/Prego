from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field

from .models import CameraRole, DetectionOutcome, Direction, SubscriberSchedule, UserRole, VisitStatus


# ---------- Auth ----------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str | None
    role: UserRole
    active: bool


class UserCreate(BaseModel):
    username: str
    full_name: str | None = None
    password: str
    role: UserRole = UserRole.OPERATOR


# ---------- Cameras ----------
class CameraBase(BaseModel):
    name: str
    role: CameraRole = CameraRole.GENERAL
    location: str | None = None
    stream_url: str | None = None
    active: bool = True


class CameraCreate(CameraBase):
    pass


class CameraUpdate(BaseModel):
    name: str | None = None
    role: CameraRole | None = None
    location: str | None = None
    stream_url: str | None = None
    active: bool | None = None


class CameraOut(CameraBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    webhook_token: str | None
    created_at: datetime


# ---------- Detection events ----------
class DetectionEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    visit_id: int | None
    camera_id: int
    direction: Direction
    plate_raw: str
    confidence: float | None
    photo_path: str | None
    outcome: DetectionOutcome
    detected_at: datetime
    operator_username: str | None = None
    override_reason: str | None = None


class DetectRequest(BaseModel):
    camera_id: int
    plate: str = Field(..., min_length=2, max_length=20)
    confidence: float | None = 0.95
    detected_at: datetime | None = None


# ---------- Visits ----------
class VisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    plate: str
    status: VisitStatus
    entry_time: datetime
    exit_time: datetime | None
    entry_camera_id: int | None
    exit_camera_id: int | None
    ticket_number: str | None
    ticket_printed: bool
    ticket_printed_at: datetime | None
    reentry_count: int
    anomaly: bool
    anomaly_note: str | None
    paid_at_entry: bool
    exit_authorized_until: datetime | None
    subscriber_group_id: int | None = None
    subscriber_group_name: str | None = None
    subscriber_over_capacity: bool = False
    expected_amount: float | None = None


class VisitDetailOut(VisitOut):
    detection_events: list[DetectionEventOut] = []


# ---------- Settings ----------
class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    parking_name: str
    address: str | None
    reentry_threshold_minutes: int
    timezone: str
    printer_enabled: bool
    printer_connection_type: str
    printer_target: str | None
    pay_on_entry_enabled: bool
    quick_exit_grace_minutes: int
    subscriber_over_capacity_grace_minutes: int
    tariff_first_block_minutes: int
    tariff_first_block_amount: float
    tariff_fraction_minutes: int
    tariff_fraction_amount: float
    tariff_daily_cap_amount: float


class SettingsUpdate(BaseModel):
    parking_name: str | None = None
    address: str | None = None
    reentry_threshold_minutes: int | None = Field(default=None, ge=1, le=180)
    timezone: str | None = None
    printer_enabled: bool | None = None
    printer_connection_type: str | None = None
    printer_target: str | None = None
    pay_on_entry_enabled: bool | None = None
    quick_exit_grace_minutes: int | None = Field(default=None, ge=1, le=60)
    subscriber_over_capacity_grace_minutes: int | None = Field(default=None, ge=1, le=60)
    tariff_first_block_minutes: int | None = Field(default=None, ge=1, le=1440)
    tariff_first_block_amount: float | None = Field(default=None, ge=0)
    tariff_fraction_minutes: int | None = Field(default=None, ge=1, le=1440)
    tariff_fraction_amount: float | None = Field(default=None, ge=0)
    tariff_daily_cap_amount: float | None = Field(default=None, ge=0)


# ---------- Pago al llegar ----------
class PayAtEntryRequest(BaseModel):
    # El monto cobrado es siempre el tope diario de la tarifa (Setting.
    # tariff_daily_cap_amount) — no se tipea manualmente, para que "pagar al
    # llegar" y "quedarse todo el día y pagar al salir" sean el mismo número.
    notes: str | None = None


# ---------- Display remoto (pantalla pública de caseta) ----------
class DisplayStateOut(BaseModel):
    parking_name: str
    camera_role: CameraRole
    has_data: bool
    plate: str | None = None
    entry_time: datetime | None = None
    exit_time: datetime | None = None
    detected_at: datetime | None = None
    paid_at_entry: bool = False
    exit_authorized_until: datetime | None = None
    subscriber_group_name: str | None = None
    subscriber_over_capacity: bool = False
    subscriber_over_capacity_grace_minutes: int = 5


# ---------- Grupos de abonados (puesto fijo con cupo compartido) ----------
class SubscriberPlateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    plate: str
    label: str | None
    active: bool


class SubscriberPlateCreate(BaseModel):
    plate: str = Field(..., min_length=2, max_length=20)
    label: str | None = None


class SubscriberGroupBase(BaseModel):
    name: str
    spot_count: int = Field(default=1, ge=1, le=500)
    schedule: SubscriberSchedule = SubscriberSchedule.ALL_DAY
    day_start: time | None = None
    day_end: time | None = None
    notes: str | None = None
    per_spot_monthly_fee: float = Field(default=1500.0, ge=0)
    extra_plate_monthly_fee: float = Field(default=300.0, ge=0)


class SubscriberGroupCreate(SubscriberGroupBase):
    pass


class SubscriberGroupUpdate(BaseModel):
    name: str | None = None
    spot_count: int | None = Field(default=None, ge=1, le=500)
    schedule: SubscriberSchedule | None = None
    day_start: time | None = None
    day_end: time | None = None
    active: bool | None = None
    notes: str | None = None
    per_spot_monthly_fee: float | None = Field(default=None, ge=0)
    extra_plate_monthly_fee: float | None = Field(default=None, ge=0)


class SubscriberGroupOut(SubscriberGroupBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    active: bool
    created_at: datetime
    plates: list[SubscriberPlateOut] = []
    occupied_count: int = 0
    # Cuota de referencia calculada: per_spot_monthly_fee × spot_count +
    # extra_plate_monthly_fee × placas que exceden spot_count.
    monthly_fee: float = 0.0


# ---------- Ticket charges (audit) ----------
class TicketChargeCreate(BaseModel):
    ticket_number: str | None = None
    plate: str
    amount: float
    charged_at: datetime | None = None
    charged_by: str | None = None
    notes: str | None = None


class TicketChargeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_number: str | None
    plate: str
    amount: float
    charged_at: datetime
    charged_by: str | None
    notes: str | None
    matched_visit_id: int | None


# ---------- Dashboard ----------
class DashboardOut(BaseModel):
    vehicles_inside: int
    entries_today: int
    exits_today: int
    tickets_printed_today: int
    reentries_today: int
    anomalies_today: int


# ---------- Video plate-reading (testing/demo feature) ----------
class VideoFrameCandidate(BaseModel):
    plate: str
    confidence: float


class VideoAnalyzeFrame(BaseModel):
    frame_index: int
    timestamp_seconds: float | None
    thumbnail_data_url: str
    candidates: list[VideoFrameCandidate]


class VideoAnalyzeResponse(BaseModel):
    frames: list[VideoAnalyzeFrame]
    engine_note: str
