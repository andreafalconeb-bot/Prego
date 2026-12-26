from datetime import datetime, time

from sqlalchemy.orm import Session

from .. import models
from .settings_service import get_settings
from .visit_service import local_time_of_day


def _within_schedule(group: models.SubscriberGroup, now: time) -> bool:
    if group.schedule == models.SubscriberSchedule.ALL_DAY:
        return True

    start = group.day_start or time(7, 0)
    end = group.day_end or time(19, 0)
    if group.schedule == models.SubscriberSchedule.NIGHT:
        start, end = (group.day_start or time(19, 0)), (group.day_end or time(7, 0))

    if start <= end:
        return start <= now < end
    return now >= start or now < end  # wraps past midnight


def count_occupied(db: Session, group: models.SubscriberGroup) -> int:
    plates = [p.plate for p in group.plates if p.active]
    if not plates:
        return 0
    return (
        db.query(models.Visit)
        .filter(models.Visit.status == models.VisitStatus.OPEN, models.Visit.plate.in_(plates))
        .count()
    )


def find_active_subscription(db: Session, plate: str, at: datetime) -> models.SubscriberGroup | None:
    """The active SubscriberGroup this plate belongs to right now, honoring
    the group's day/night schedule window — or None if the plate isn't a
    subscriber, or its group's window doesn't cover `at`.
    """
    sub_plate = (
        db.query(models.SubscriberPlate)
        .join(models.SubscriberGroup)
        .filter(
            models.SubscriberPlate.plate == plate,
            models.SubscriberPlate.active.is_(True),
            models.SubscriberGroup.active.is_(True),
        )
        .first()
    )
    if sub_plate is None:
        return None

    setting = get_settings(db)
    now = local_time_of_day(at, setting.timezone)
    if not _within_schedule(sub_plate.group, now):
        return None
    return sub_plate.group
