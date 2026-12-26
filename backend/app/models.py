import enum
from datetime import datetime, time

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class CameraRole(str, enum.Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    GENERAL = "GENERAL"


class SubscriberSchedule(str, enum.Enum):
    ALL_DAY = "ALL_DAY"
    DAY = "DAY"
    NIGHT = "NIGHT"


class SubscriberGroup(Base):
    """A fixed-spot subscription shared by a pool of plates: an individual
    with several personal cars (spot_count=1) and a nearby company/clinic
    that reserves several spots for a larger pool of plates (spot_count=N)
    are the same case — the only difference is the number. The invariant
    enforced is: never more than `spot_count` of this group's plates open
    (inside) at the same time.
    """

    __tablename__ = "subscriber_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    spot_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    schedule: Mapped[SubscriberSchedule] = mapped_column(Enum(SubscriberSchedule), default=SubscriberSchedule.ALL_DAY)
    # Only meaningful when schedule is DAY or NIGHT; a NIGHT window may wrap
    # past midnight (e.g. 19:00-07:00).
    day_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    day_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Cuota mensual de referencia (informativa — el cobro real se hace fuera
    # de Prego, ej. transferencia): precio por cada puesto reservado, más un
    # recargo por cada placa habilitada que exceda la cantidad de puestos.
    per_spot_monthly_fee: Mapped[float] = mapped_column(Float, default=1500.0)
    extra_plate_monthly_fee: Mapped[float] = mapped_column(Float, default=300.0)

    plates: Mapped[list["SubscriberPlate"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", order_by="SubscriberPlate.id"
    )


class SubscriberPlate(Base):
    __tablename__ = "subscriber_plates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("subscriber_groups.id"), nullable=False, index=True)
    plate: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    group: Mapped["SubscriberGroup"] = relationship(back_populates="plates")


class Direction(str, enum.Enum):
    IN = "IN"
    OUT = "OUT"


class VisitStatus(str, enum.Enum):
    OPEN = "OPEN"
    EXITED = "EXITED"
    # Entered and left again within the quick-exit grace window (see
    # Setting.quick_exit_grace_minutes) — there's no barrier, so a vehicle can
    # be read at entry and simply back out/leave without ever really staying.
    # Treated as if it never happened: no charge, frees up any subscriber spot.
    CANCELLED = "CANCELLED"


class DetectionOutcome(str, enum.Enum):
    NEW_ENTRY = "NEW_ENTRY"
    SAME_STAY_REENTRY = "SAME_STAY_REENTRY"
    EXIT = "EXIT"
    DUPLICATE_ENTRY_ANOMALY = "DUPLICATE_ENTRY_ANOMALY"
    EXIT_WITHOUT_ENTRY_ANOMALY = "EXIT_WITHOUT_ENTRY_ANOMALY"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"
    CANCELLED_QUICK_EXIT = "CANCELLED_QUICK_EXIT"


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[CameraRole] = mapped_column(Enum(CameraRole), default=CameraRole.GENERAL)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stream_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Secret used to authenticate inbound pushes from an ANPR camera's own
    # webhook (e.g. a TGW IPC's SendAlarmData call) instead of a user session.
    webhook_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    detection_events: Mapped[list["DetectionEvent"]] = relationship(back_populates="camera")


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plate: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    status: Mapped[VisitStatus] = mapped_column(Enum(VisitStatus), default=VisitStatus.OPEN, index=True)

    entry_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    exit_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    entry_camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"), nullable=True)
    exit_camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"), nullable=True)

    ticket_number: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    ticket_printed: Mapped[bool] = mapped_column(Boolean, default=False)
    ticket_printed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    reentry_count: Mapped[int] = mapped_column(Integer, default=0)
    anomaly: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly_note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # "Pago al llegar": the visitor paid a flat day rate at entry instead of
    # at exit. Grants one automatic exit, valid through the rest of the
    # calendar day (see exit_authorized_until) — consumed the moment this
    # Visit closes, since any later entry always starts a brand new Visit.
    paid_at_entry: Mapped[bool] = mapped_column(Boolean, default=False)
    exit_authorized_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Set when the plate matched an active SubscriberGroup at entry time,
    # whether or not the group had a free spot (see subscriber_service).
    subscriber_group_id: Mapped[int | None] = mapped_column(ForeignKey("subscriber_groups.id"), nullable=True)
    subscriber_over_capacity: Mapped[bool] = mapped_column(Boolean, default=False)

    # Monto que corresponde cobrar según la tarifa (ver tariff_service): 0
    # si está cubierta por una cuota de abonado o fue anulada, igual al tope
    # diario si pagó al llegar. Se calcula y persiste al cerrar la visita —
    # el cobro real en caja sigue siendo manual (ver TicketCharge), esto es
    # solo la referencia para el operador y para la auditoría.
    expected_amount: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    entry_camera: Mapped["Camera | None"] = relationship(foreign_keys=[entry_camera_id])
    exit_camera: Mapped["Camera | None"] = relationship(foreign_keys=[exit_camera_id])
    detection_events: Mapped[list["DetectionEvent"]] = relationship(back_populates="visit", order_by="DetectionEvent.detected_at")
    ticket_charges: Mapped[list["TicketCharge"]] = relationship(back_populates="matched_visit")
    subscriber_group: Mapped["SubscriberGroup | None"] = relationship()

    @property
    def subscriber_group_name(self) -> str | None:
        return self.subscriber_group.name if self.subscriber_group else None


class DetectionEvent(Base):
    __tablename__ = "detection_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id"), nullable=True, index=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id"), nullable=False)

    direction: Mapped[Direction] = mapped_column(Enum(Direction), nullable=False)
    plate_raw: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    outcome: Mapped[DetectionOutcome] = mapped_column(Enum(DetectionOutcome), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Set only for a MANUAL_OVERRIDE event: who triggered it (e.g. the exit
    # key-switch for when the camera/network/payment check fails) and why,
    # so it can never be mistaken for a normal automated reading.
    operator_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    override_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    visit: Mapped["Visit | None"] = relationship(back_populates="detection_events")
    camera: Mapped["Camera"] = relationship(back_populates="detection_events")
    operator: Mapped["User | None"] = relationship()

    @property
    def operator_username(self) -> str | None:
        return self.operator.username if self.operator else None


class TicketCharge(Base):
    """Manual record of a ticket collected/charged at exit, entered by staff for audit reconciliation."""

    __tablename__ = "ticket_charges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    plate: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    charged_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    charged_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    matched_visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    matched_visit: Mapped["Visit | None"] = relationship(back_populates="ticket_charges")


class Setting(Base):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    parking_name: Mapped[str] = mapped_column(String(200), default="Estacionamiento")
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reentry_threshold_minutes: Mapped[int] = mapped_column(Integer, default=10)
    # If a vehicle enters and exits again within this many minutes (and never
    # triggered a same-stay re-entry), the whole stay is annulled: no charge.
    # There's no barrier, so a car can be read at entry and simply back out,
    # e.g. a failed maneuver. A subscriber-group plate that arrived with no
    # free spot gets its own, longer grace period (subscriber_over_capacity_
    # grace_minutes below), since leaving is a deliberate decision prompted by
    # the entry display, not just a quick in-and-out.
    quick_exit_grace_minutes: Mapped[int] = mapped_column(Integer, default=3)
    subscriber_over_capacity_grace_minutes: Mapped[int] = mapped_column(Integer, default=5)
    timezone: Mapped[str] = mapped_column(String(60), default="America/Mexico_City")

    # Tarifa de visitantes: primer bloque a monto plano, luego una fracción
    # cobrada cada N minutos, hasta un tope diario. El tope aplica una sola
    # vez por estadía continua, sin importar cuántos días calendario cruce.
    tariff_first_block_minutes: Mapped[int] = mapped_column(Integer, default=60)
    tariff_first_block_amount: Mapped[float] = mapped_column(Float, default=50.0)
    tariff_fraction_minutes: Mapped[int] = mapped_column(Integer, default=15)
    tariff_fraction_amount: Mapped[float] = mapped_column(Float, default=10.0)
    tariff_daily_cap_amount: Mapped[float] = mapped_column(Float, default=300.0)

    printer_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    printer_connection_type: Mapped[str] = mapped_column(String(20), default="dummy")  # dummy | network | usb
    printer_target: Mapped[str | None] = mapped_column(String(120), nullable=True)  # ip:port or usb path

    # Whether staff may collect a flat day-rate payment at entry (instead of
    # at exit), which then authorizes one automatic exit for the rest of the
    # calendar day. See Visit.paid_at_entry / exit_authorized_until.
    pay_on_entry_enabled: Mapped[bool] = mapped_column(Boolean, default=False)

    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.OPERATOR)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
