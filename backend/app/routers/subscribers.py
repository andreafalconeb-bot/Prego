from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..services.subscriber_service import count_occupied
from ..services.tariff_service import compute_group_monthly_fee
from ..services.visit_service import normalize_plate

router = APIRouter(prefix="/api/subscriber-groups", tags=["subscribers"])


def _to_out(group: models.SubscriberGroup, db: Session) -> schemas.SubscriberGroupOut:
    out = schemas.SubscriberGroupOut.model_validate(group)
    out.occupied_count = count_occupied(db, group)
    out.monthly_fee = compute_group_monthly_fee(group)
    return out


@router.get("", response_model=list[schemas.SubscriberGroupOut])
def list_groups(db: Session = Depends(get_db), _user: models.User = Depends(get_current_user)):
    groups = db.query(models.SubscriberGroup).order_by(models.SubscriberGroup.id).all()
    return [_to_out(g, db) for g in groups]


@router.post("", response_model=schemas.SubscriberGroupOut, status_code=201)
def create_group(
    payload: schemas.SubscriberGroupCreate,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(require_admin),
):
    group = models.SubscriberGroup(**payload.model_dump())
    db.add(group)
    db.commit()
    db.refresh(group)
    return _to_out(group, db)


@router.patch("/{group_id}", response_model=schemas.SubscriberGroupOut)
def update_group(
    group_id: int,
    payload: schemas.SubscriberGroupUpdate,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(require_admin),
):
    group = db.get(models.SubscriberGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Grupo de abonados no encontrado")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(group, field, value)
    db.commit()
    db.refresh(group)
    return _to_out(group, db)


@router.delete("/{group_id}", status_code=204)
def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(require_admin),
):
    group = db.get(models.SubscriberGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Grupo de abonados no encontrado")
    db.delete(group)
    db.commit()
    return None


@router.post("/{group_id}/plates", response_model=schemas.SubscriberGroupOut, status_code=201)
def add_plate(
    group_id: int,
    payload: schemas.SubscriberPlateCreate,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(require_admin),
):
    group = db.get(models.SubscriberGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Grupo de abonados no encontrado")

    plate = normalize_plate(payload.plate)
    existing = (
        db.query(models.SubscriberPlate)
        .filter(models.SubscriberPlate.plate == plate, models.SubscriberPlate.active.is_(True))
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"La placa {plate} ya está activa en el grupo '{existing.group.name}'",
        )

    db.add(models.SubscriberPlate(group_id=group.id, plate=plate, label=payload.label))
    db.commit()
    db.refresh(group)
    return _to_out(group, db)


@router.delete("/{group_id}/plates/{plate_id}", response_model=schemas.SubscriberGroupOut)
def remove_plate(
    group_id: int,
    plate_id: int,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(require_admin),
):
    group = db.get(models.SubscriberGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Grupo de abonados no encontrado")
    plate = db.get(models.SubscriberPlate, plate_id)
    if plate is None or plate.group_id != group_id:
        raise HTTPException(status_code=404, detail="Placa no encontrada en este grupo")
    db.delete(plate)
    db.commit()
    db.refresh(group)
    return _to_out(group, db)
