from datetime import datetime, time, timedelta

from app import models
from app.services import subscriber_service, visit_service


def _make_group(db, name="Clínica XYZ", spot_count=4, schedule=models.SubscriberSchedule.ALL_DAY, **kw):
    group = models.SubscriberGroup(name=name, spot_count=spot_count, schedule=schedule, **kw)
    db.add(group)
    db.commit()
    db.refresh(group)
    return group


def _add_plate(db, group, plate):
    sp = models.SubscriberPlate(group_id=group.id, plate=plate)
    db.add(sp)
    db.commit()
    return sp


def test_individual_with_several_cars_is_one_group_spot_count_one(db, entry_camera):
    group = _make_group(db, name="Juan Pérez", spot_count=1)
    for p in ("AAA111", "BBB222", "CCC333"):
        _add_plate(db, group, p)

    event1 = visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, None, None)
    visit1 = db.get(models.Visit, event1.visit_id)
    assert visit1.subscriber_group_id == group.id
    assert visit1.anomaly is False

    # A second car from the same person, while the first is still inside:
    # the group only has 1 spot, so this one gets flagged over capacity.
    event2 = visit_service.handle_detection(db, entry_camera, "BBB222", 0.9, None, None)
    visit2 = db.get(models.Visit, event2.visit_id)
    assert visit2.subscriber_group_id == group.id
    assert visit2.anomaly is True
    assert "cupo de 1" in visit2.anomaly_note


def test_company_group_allows_up_to_spot_count_concurrently(db, entry_camera):
    group = _make_group(db, name="Clínica XYZ", spot_count=4)
    plates = ["AAA111", "BBB222", "CCC333", "DDD444", "EEE555"]
    for p in plates:
        _add_plate(db, group, p)

    visits = []
    for p in plates:
        event = visit_service.handle_detection(db, entry_camera, p, 0.9, None, None)
        visits.append(db.get(models.Visit, event.visit_id))

    for v in visits[:4]:
        assert v.subscriber_group_id == group.id
        assert v.anomaly is False
    assert visits[4].anomaly is True
    assert "5 vehículos del grupo" in visits[4].anomaly_note


def test_exit_frees_up_a_spot_for_the_next_entry(db, entry_camera, exit_camera):
    group = _make_group(db, name="Juan Pérez", spot_count=1)
    for p in ("AAA111", "BBB222"):
        _add_plate(db, group, p)

    entry_at = datetime(2026, 1, 15, 18, 0, 0)
    # A real stay, well beyond the quick-exit grace window, so it closes as a
    # normal EXITED visit instead of being auto-cancelled.
    exit_at = entry_at + timedelta(hours=1)
    event1 = visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, entry_at, None)
    visit_service.handle_detection(db, exit_camera, "AAA111", 0.9, exit_at, None)

    event2 = visit_service.handle_detection(db, entry_camera, "BBB222", 0.9, exit_at, None)
    visit2 = db.get(models.Visit, event2.visit_id)
    assert visit2.anomaly is False
    assert db.get(models.Visit, event1.visit_id).status == models.VisitStatus.EXITED


def test_night_group_does_not_apply_during_the_day(db):
    group = _make_group(
        db,
        name="Juan (nocturno)",
        spot_count=1,
        schedule=models.SubscriberSchedule.NIGHT,
        day_start=time(19, 0),
        day_end=time(7, 0),
    )
    _add_plate(db, group, "NOC999")

    # Default parking timezone is America/Mexico_City (UTC-6): 18:00 UTC is noon local.
    noon_utc = datetime(2026, 1, 15, 18, 0, 0)
    found = subscriber_service.find_active_subscription(db, "NOC999", noon_utc)
    assert found is None


def test_night_group_applies_at_night(db):
    group = _make_group(
        db,
        name="Juan (nocturno)",
        spot_count=1,
        schedule=models.SubscriberSchedule.NIGHT,
        day_start=time(19, 0),
        day_end=time(7, 0),
    )
    _add_plate(db, group, "NOC999")

    # 05:00 UTC is 23:00 local (UTC-6) — well within the 19:00-07:00 night window.
    night_utc = datetime(2026, 1, 15, 5, 0, 0)
    found = subscriber_service.find_active_subscription(db, "NOC999", night_utc)
    assert found is not None
    assert found.id == group.id


def test_inactive_plate_is_not_a_subscriber(db, entry_camera):
    group = _make_group(db, spot_count=1)
    sp = _add_plate(db, group, "AAA111")
    sp.active = False
    db.commit()

    event = visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, None, None)
    visit = db.get(models.Visit, event.visit_id)
    assert visit.subscriber_group_id is None


def test_unrecognized_plate_has_no_subscription(db, entry_camera):
    event = visit_service.handle_detection(db, entry_camera, "ZZZ000", 0.9, None, None)
    visit = db.get(models.Visit, event.visit_id)
    assert visit.subscriber_group_id is None
    assert visit.anomaly is False
