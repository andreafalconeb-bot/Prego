from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from .. import models
from . import tariff_service, ticket_service
from .photo_service import save_photo_with_timestamp
from .settings_service import get_settings


def normalize_plate(plate: str) -> str:
    return plate.strip().upper().replace(" ", "").replace("-", "")


def end_of_local_day(reference: datetime, tz_name: str) -> datetime:
    """Naive UTC timestamp for 23:59:59.999999 of `reference`'s calendar day
    in the parking lot's configured timezone. `reference` is itself assumed
    to be a naive UTC datetime, consistent with the rest of this app (which
    never stores timezone-aware datetimes).
    """
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone.utc
    local = reference.replace(tzinfo=timezone.utc).astimezone(tz)
    local_end = local.replace(hour=23, minute=59, second=59, microsecond=999999)
    return local_end.astimezone(timezone.utc).replace(tzinfo=None)


def local_time_of_day(reference: datetime, tz_name: str):
    """The time-of-day (ignoring the date) that `reference` — a naive UTC
    datetime — falls on in the parking lot's configured timezone.
    """
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone.utc
    return reference.replace(tzinfo=timezone.utc).astimezone(tz).time()


def _latest_visit_for_plate(db: Session, plate: str) -> models.Visit | None:
    return (
        db.query(models.Visit)
        .filter(models.Visit.plate == plate)
        .order_by(models.Visit.entry_time.desc(), models.Visit.id.desc())
        .first()
    )


def _handle_entry(
    db: Session, setting: models.Setting, camera: models.Camera, plate: str, detected_at: datetime
) -> tuple[models.Visit, models.DetectionOutcome]:
    last_visit = _latest_visit_for_plate(db, plate)

    if last_visit is not None and last_visit.status == models.VisitStatus.OPEN:
        # Vehicle is already recorded as inside; another entry read is treated as
        # noise (e.g. the ALPR fired twice on the same pass) rather than a new stay.
        last_visit.anomaly = True
        last_visit.anomaly_note = (
            "Lectura de entrada mientras el vehículo ya estaba marcado como dentro"
        )
        return last_visit, models.DetectionOutcome.DUPLICATE_ENTRY_ANOMALY

    if (
        last_visit is not None
        and last_visit.status in (models.VisitStatus.EXITED, models.VisitStatus.CANCELLED)
        and not last_visit.paid_at_entry
    ):
        # A visit that paid its flat day rate at entry never gets the
        # same-stay grace window: its one authorized exit is consumed the
        # moment it leaves, so any later entry — even seconds later — is a
        # brand new visit requiring its own payment.
        gap_minutes = (detected_at - last_visit.exit_time).total_seconds() / 60.0
        if gap_minutes < setting.reentry_threshold_minutes:
            # Same stay: the car left and came back to maneuver/reposition within
            # the configured grace window. Keep the original entry_time, clear the
            # exit so the stay is "open" again, and do NOT issue a new ticket. This
            # also un-cancels a visit the quick-exit grace rule had just annulled —
            # it wasn't a dead end after all, the car just came right back.
            was_cancelled = last_visit.status == models.VisitStatus.CANCELLED
            last_visit.status = models.VisitStatus.OPEN
            last_visit.exit_time = None
            last_visit.reentry_count += 1
            if was_cancelled:
                last_visit.anomaly_note = None
                last_visit.expected_amount = None
            return last_visit, models.DetectionOutcome.SAME_STAY_REENTRY

    visit = models.Visit(
        plate=plate,
        status=models.VisitStatus.OPEN,
        entry_time=detected_at,
        entry_camera_id=camera.id,
    )
    db.add(visit)
    db.flush()

    # Local import: subscriber_service itself imports local_time_of_day from
    # this module, so importing it at module scope here would be circular.
    from . import subscriber_service

    group = subscriber_service.find_active_subscription(db, plate, detected_at)
    if group is not None:
        visit.subscriber_group_id = group.id
        # This new visit is already flushed as OPEN, so it's included below —
        # going over spot_count means THIS entry is the one that overflowed.
        occupied = subscriber_service.count_occupied(db, group)
        if occupied > group.spot_count:
            visit.subscriber_over_capacity = True
            visit.anomaly = True
            visit.anomaly_note = (
                f"Grupo de abonados '{group.name}' superó su cupo de {group.spot_count} "
                f"puesto(s) ({occupied} vehículos del grupo dentro)"
            )

    ticket_service.issue_entry_ticket(db, setting, visit, detected_at)
    return visit, models.DetectionOutcome.NEW_ENTRY


def _handle_exit(
    db: Session,
    setting: models.Setting,
    camera: models.Camera,
    plate: str,
    detected_at: datetime,
    auto_cancel: bool = True,
) -> tuple[models.Visit, models.DetectionOutcome]:
    open_visit = (
        db.query(models.Visit)
        .filter(models.Visit.plate == plate, models.Visit.status == models.VisitStatus.OPEN)
        .order_by(models.Visit.entry_time.desc())
        .first()
    )

    if open_visit is not None:
        stay_minutes = (detected_at - open_visit.entry_time).total_seconds() / 60.0
        grace_minutes = (
            setting.subscriber_over_capacity_grace_minutes
            if open_visit.subscriber_over_capacity
            else setting.quick_exit_grace_minutes
        )
        if (
            auto_cancel
            and open_visit.reentry_count == 0
            and not open_visit.paid_at_entry
            and stay_minutes < grace_minutes
        ):
            # No barrier stops the car physically: it may have been read at
            # entry and simply backed out/left — for lack of a free spot in
            # its subscriber group, or any other reason. Treat the whole stay
            # as if it never happened: no charge, frees up the spot again.
            open_visit.status = models.VisitStatus.CANCELLED
            open_visit.exit_time = detected_at
            open_visit.exit_camera_id = camera.id
            open_visit.anomaly = False
            reason = (
                "no había cupo disponible en su grupo de abonados"
                if open_visit.subscriber_over_capacity
                else "posible maniobra de reversa sin llegar a estacionar"
            )
            open_visit.anomaly_note = (
                f"Entrada anulada: salió a los {stay_minutes:.1f} min ({reason}); no se cobra."
            )
            open_visit.expected_amount = 0.0
            return open_visit, models.DetectionOutcome.CANCELLED_QUICK_EXIT

        open_visit.status = models.VisitStatus.EXITED
        open_visit.exit_time = detected_at
        open_visit.exit_camera_id = camera.id
        open_visit.expected_amount = tariff_service.compute_expected_amount(open_visit, setting, detected_at)
        return open_visit, models.DetectionOutcome.EXIT

    visit = models.Visit(
        plate=plate,
        status=models.VisitStatus.EXITED,
        entry_time=detected_at,
        exit_time=detected_at,
        exit_camera_id=camera.id,
        anomaly=True,
        anomaly_note="Salida detectada sin una entrada registrada previamente",
    )
    visit.expected_amount = tariff_service.compute_expected_amount(visit, setting, detected_at)
    db.add(visit)
    db.flush()
    return visit, models.DetectionOutcome.EXIT_WITHOUT_ENTRY_ANOMALY


def handle_detection(
    db: Session,
    camera: models.Camera,
    plate: str,
    confidence: float | None,
    detected_at: datetime | None,
    image_bytes: bytes | None,
) -> models.DetectionEvent:
    """Core business rule: decide whether a plate read at a camera is a brand
    new entry, an exit, a same-stay re-entry (within the configurable grace
    period), or an anomaly — then persist the photo (with a burned-in
    date/time stamp), update/create the Visit, and issue a ticket when (and
    only when) it's genuinely a new entry.
    """
    if camera.role not in (models.CameraRole.ENTRY, models.CameraRole.EXIT):
        raise ValueError("La cámara debe tener rol ENTRY o EXIT para procesar detecciones")

    plate = normalize_plate(plate)
    detected_at = detected_at or datetime.utcnow()
    setting = get_settings(db)

    if camera.role == models.CameraRole.ENTRY:
        direction = models.Direction.IN
        visit, outcome = _handle_entry(db, setting, camera, plate, detected_at)
    else:
        direction = models.Direction.OUT
        visit, outcome = _handle_exit(db, setting, camera, plate, detected_at)

    photo_path = save_photo_with_timestamp(image_bytes, plate, detected_at, camera.name)

    event = models.DetectionEvent(
        visit_id=visit.id,
        camera_id=camera.id,
        direction=direction,
        plate_raw=plate,
        confidence=confidence,
        photo_path=photo_path,
        outcome=outcome,
        detected_at=detected_at,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def handle_manual_override(
    db: Session,
    camera: models.Camera,
    plate: str,
    reason: str,
    operator_user_id: int,
    image_bytes: bytes,
) -> models.DetectionEvent:
    """An operator manually lets a vehicle in/out instead of the normal
    ALPR-driven flow — e.g. the camera failed to read the plate, or the
    network/barrier relay is down. Reuses the same entry/exit/re-entry state
    machine (so tickets and visit stays stay consistent), but is always
    recorded as an anomaly tied to the operator and a mandatory reason/photo,
    so it can never pass as a normal automated reading in reports or audits.
    """
    if camera.role not in (models.CameraRole.ENTRY, models.CameraRole.EXIT):
        raise ValueError("La cámara debe tener rol ENTRY o EXIT para procesar un override manual")

    plate = normalize_plate(plate)
    detected_at = datetime.utcnow()
    setting = get_settings(db)

    if camera.role == models.CameraRole.ENTRY:
        direction = models.Direction.IN
        visit, _ = _handle_entry(db, setting, camera, plate, detected_at)
    else:
        direction = models.Direction.OUT
        # A manual override is a deliberate staff action, never silently
        # auto-cancelled by the quick-exit grace rule.
        visit, _ = _handle_exit(db, setting, camera, plate, detected_at, auto_cancel=False)

    visit.anomaly = True
    visit.anomaly_note = f"Override manual del operador: {reason}"

    photo_path = save_photo_with_timestamp(image_bytes, plate, detected_at, camera.name)

    event = models.DetectionEvent(
        visit_id=visit.id,
        camera_id=camera.id,
        direction=direction,
        plate_raw=plate,
        confidence=None,
        photo_path=photo_path,
        outcome=models.DetectionOutcome.MANUAL_OVERRIDE,
        detected_at=detected_at,
        operator_user_id=operator_user_id,
        override_reason=reason,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
