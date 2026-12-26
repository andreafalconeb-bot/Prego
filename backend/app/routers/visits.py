from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..database import get_db
from ..deps import get_current_user
from ..services import visit_service
from ..services.settings_service import get_settings

router = APIRouter(prefix="/api/visits", tags=["visits"])


@router.get("", response_model=list[schemas.VisitOut])
def list_visits(
    plate: str | None = None,
    status: models.VisitStatus | None = None,
    day: date | None = None,
    anomaly: bool | None = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    _user: models.User = Depends(get_current_user),
):
    query = db.query(models.Visit)
    if plate:
        query = query.filter(models.Visit.plate == visit_service.normalize_plate(plate))
    if status:
        query = query.filter(models.Visit.status == status)
    if anomaly is not None:
        query = query.filter(models.Visit.anomaly == anomaly)
    if day:
        start = datetime.combine(day, time.min)
        end = start + timedelta(days=1)
        query = query.filter(
            models.Visit.entry_time < end,
            (models.Visit.exit_time.is_(None)) | (models.Visit.exit_time >= start),
        )
    return (
        query.order_by(models.Visit.entry_time.desc())
        .offset(offset)
        .limit(min(limit, 500))
        .all()
    )


@router.get("/{visit_id}", response_model=schemas.VisitDetailOut)
def get_visit(
    visit_id: int,
    db: Session = Depends(get_db),
    _user: models.User = Depends(get_current_user),
):
    visit = (
        db.query(models.Visit)
        .options(joinedload(models.Visit.detection_events))
        .filter(models.Visit.id == visit_id)
        .first()
    )
    if visit is None:
        raise HTTPException(status_code=404, detail="Visita no encontrada")
    return visit


@router.post("/{visit_id}/pay-at-entry", response_model=schemas.VisitOut)
def pay_at_entry(
    visit_id: int,
    payload: schemas.PayAtEntryRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    """Records a flat day-rate payment collected at entry. Grants this visit
    one automatic exit, valid through the rest of the calendar day — a
    later entry (even the same day) always starts a fresh visit/ticket, see
    visit_service._handle_entry.
    """
    setting = get_settings(db)
    if not setting.pay_on_entry_enabled:
        raise HTTPException(status_code=400, detail="El pago al llegar no está habilitado en Configuración")

    visit = db.get(models.Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=404, detail="Visita no encontrada")
    if visit.status != models.VisitStatus.OPEN:
        raise HTTPException(status_code=400, detail="Solo se puede cobrar al llegar una visita que sigue dentro")
    if visit.paid_at_entry:
        raise HTTPException(status_code=400, detail="Esta visita ya fue marcada como pagada al llegar")

    now = datetime.utcnow()
    charge = models.TicketCharge(
        ticket_number=visit.ticket_number,
        plate=visit.plate,
        amount=setting.tariff_daily_cap_amount,
        charged_at=now,
        charged_by=user.username,
        notes=payload.notes or "Pago al llegar (tarifa del día)",
        matched_visit_id=visit.id,
    )
    db.add(charge)

    visit.paid_at_entry = True
    visit.exit_authorized_until = visit_service.end_of_local_day(now, setting.timezone)
    visit.expected_amount = setting.tariff_daily_cap_amount

    db.commit()
    db.refresh(visit)
    return visit
