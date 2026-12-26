from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services.settings_service import get_settings

router = APIRouter(prefix="/api/public/display", tags=["display"])

# How long after a reading the booth screen keeps showing it before falling
# back to its idle state ("waiting for the next vehicle"). Keeps a display
# from showing yesterday's last car forever once traffic stops.
FRESHNESS_SECONDS = 120


@router.get("/{camera_id}", response_model=schemas.DisplayStateOut)
def get_display_state(camera_id: int, db: Session = Depends(get_db)):
    """Public, unauthenticated: what the booth screen for this camera should
    show right now. No login is possible on a kiosk monitor with no
    keyboard, and the data shown (a plate and a time) is exactly what the
    camera already displays to anyone standing in front of it.
    """
    camera = db.get(models.Camera, camera_id)
    if camera is None or not camera.active:
        raise HTTPException(status_code=404, detail="Cámara no encontrada")

    setting = get_settings(db)
    idle = schemas.DisplayStateOut(
        parking_name=setting.parking_name, camera_role=camera.role, has_data=False
    )

    event = (
        db.query(models.DetectionEvent)
        .filter(models.DetectionEvent.camera_id == camera_id)
        .order_by(models.DetectionEvent.detected_at.desc(), models.DetectionEvent.id.desc())
        .first()
    )
    if event is None:
        return idle

    age_seconds = (datetime.utcnow() - event.detected_at).total_seconds()
    if age_seconds > FRESHNESS_SECONDS:
        return idle

    visit = db.get(models.Visit, event.visit_id) if event.visit_id else None
    return schemas.DisplayStateOut(
        parking_name=setting.parking_name,
        camera_role=camera.role,
        has_data=True,
        plate=event.plate_raw,
        entry_time=visit.entry_time if visit else None,
        exit_time=visit.exit_time if visit else None,
        detected_at=event.detected_at,
        paid_at_entry=visit.paid_at_entry if visit else False,
        exit_authorized_until=visit.exit_authorized_until if visit else None,
        subscriber_group_name=visit.subscriber_group_name if visit else None,
        subscriber_over_capacity=visit.subscriber_over_capacity if visit else False,
        subscriber_over_capacity_grace_minutes=setting.subscriber_over_capacity_grace_minutes,
    )
