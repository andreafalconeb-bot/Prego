from datetime import datetime, timedelta

from app import models
from app.services import visit_service
from app.services.settings_service import get_settings


def test_quick_exit_is_cancelled_without_charge(db, entry_camera, exit_camera):
    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    exit_event = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=2), None
    )

    assert exit_event.outcome == models.DetectionOutcome.CANCELLED_QUICK_EXIT
    visit = db.get(models.Visit, entry_event.visit_id)
    assert visit.status == models.VisitStatus.CANCELLED
    assert visit.anomaly is False
    assert "no se cobra" in visit.anomaly_note


def test_exit_past_grace_window_is_a_normal_exit(db, entry_camera, exit_camera):
    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    exit_event = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=10), None
    )

    assert exit_event.outcome == models.DetectionOutcome.EXIT
    visit = db.get(models.Visit, entry_event.visit_id)
    assert visit.status == models.VisitStatus.EXITED


def test_grace_minutes_is_configurable(db, entry_camera, exit_camera):
    setting = get_settings(db)
    setting.quick_exit_grace_minutes = 1
    db.commit()

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    exit_event = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=2), None
    )

    assert exit_event.outcome == models.DetectionOutcome.EXIT


def test_subscriber_over_capacity_gets_its_own_longer_grace_period(db, entry_camera, exit_camera):
    # Defaults: 3 min for normal visitors, 5 min for a subscriber group at
    # capacity — a deliberate choice prompted by the entry display, not just
    # a failed maneuver, so it gets more time.
    setting = get_settings(db)
    assert setting.quick_exit_grace_minutes == 3
    assert setting.subscriber_over_capacity_grace_minutes == 5

    group = models.SubscriberGroup(name="Clínica XYZ", spot_count=1)
    db.add(group)
    db.commit()
    db.refresh(group)
    db.add(models.SubscriberPlate(group_id=group.id, plate="AAA111"))
    db.add(models.SubscriberPlate(group_id=group.id, plate="BBB222"))
    db.commit()

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, t0, None)
    over_capacity = visit_service.handle_detection(db, entry_camera, "BBB222", 0.9, t0, None)
    over_capacity_visit = db.get(models.Visit, over_capacity.visit_id)
    assert over_capacity_visit.subscriber_over_capacity is True

    # At 4 minutes: past the 3-minute normal grace, but still within the
    # 5-minute subscriber grace — must still be cancelled.
    exit_event = visit_service.handle_detection(
        db, exit_camera, "BBB222", 0.9, t0 + timedelta(minutes=4), None
    )
    assert exit_event.outcome == models.DetectionOutcome.CANCELLED_QUICK_EXIT

    # A normal (non-subscriber) visitor exiting at the same 4-minute mark is
    # NOT cancelled — that's past its own 3-minute grace.
    visit_service.handle_detection(db, entry_camera, "ZZZ999", 0.9, t0, None)
    normal_exit = visit_service.handle_detection(
        db, exit_camera, "ZZZ999", 0.9, t0 + timedelta(minutes=4), None
    )
    assert normal_exit.outcome == models.DetectionOutcome.EXIT


def test_reentry_after_a_cancelled_exit_reopens_the_same_visit(db, entry_camera, exit_camera):
    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    visit_service.handle_detection(db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=2), None)

    reentry_event = visit_service.handle_detection(
        db, entry_camera, "abc123", 0.9, t0 + timedelta(minutes=4), None
    )
    assert reentry_event.outcome == models.DetectionOutcome.SAME_STAY_REENTRY
    assert reentry_event.visit_id == entry_event.visit_id

    visit = db.get(models.Visit, entry_event.visit_id)
    assert visit.status == models.VisitStatus.OPEN
    assert visit.anomaly_note is None

    # Closing it now, well past the grace window from the ORIGINAL entry time,
    # must NOT re-trigger cancellation again: reentry_count is no longer 0.
    final_exit = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(hours=1), None
    )
    assert final_exit.outcome == models.DetectionOutcome.EXIT
    assert db.get(models.Visit, entry_event.visit_id).status == models.VisitStatus.EXITED


def test_cancellation_frees_a_subscriber_group_spot_immediately(db, entry_camera, exit_camera):
    group = models.SubscriberGroup(name="Juan Pérez", spot_count=1)
    db.add(group)
    db.commit()
    db.refresh(group)
    for p in ("AAA111", "BBB222"):
        db.add(models.SubscriberPlate(group_id=group.id, plate=p))
    db.commit()

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    first = visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, t0, None)
    first_visit = db.get(models.Visit, first.visit_id)
    assert first_visit.subscriber_over_capacity is False

    second = visit_service.handle_detection(db, entry_camera, "BBB222", 0.9, t0, None)
    second_visit = db.get(models.Visit, second.visit_id)
    assert second_visit.subscriber_over_capacity is True
    assert second_visit.anomaly is True

    # BBB222 backs out within the grace window: the attempt is annulled...
    visit_service.handle_detection(db, exit_camera, "BBB222", 0.9, t0 + timedelta(minutes=1), None)
    assert db.get(models.Visit, second.visit_id).status == models.VisitStatus.CANCELLED

    # ...and AAA111 (the one that actually occupied the only spot) leaves too.
    visit_service.handle_detection(db, exit_camera, "AAA111", 0.9, t0 + timedelta(minutes=15), None)

    # Now the spot is genuinely free again for a later arrival of either plate.
    third = visit_service.handle_detection(
        db, entry_camera, "BBB222", 0.9, t0 + timedelta(minutes=20), None
    )
    third_visit = db.get(models.Visit, third.visit_id)
    assert third_visit.subscriber_over_capacity is False
    assert third_visit.anomaly is False


def test_paid_at_entry_visit_is_never_auto_cancelled(db, entry_camera, exit_camera):
    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    visit = db.get(models.Visit, entry_event.visit_id)
    visit.paid_at_entry = True
    visit.exit_authorized_until = visit_service.end_of_local_day(t0, get_settings(db).timezone)
    db.commit()

    exit_event = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=1), None
    )
    assert exit_event.outcome == models.DetectionOutcome.EXIT
    assert db.get(models.Visit, entry_event.visit_id).status == models.VisitStatus.EXITED


def test_manual_override_exit_is_never_auto_cancelled(db, entry_camera, exit_camera):
    import io

    from PIL import Image

    from app import models as m

    user = m.User(username="op1", hashed_password="x", role=m.UserRole.OPERATOR, active=True)
    db.add(user)
    db.commit()
    db.refresh(user)

    def _photo():
        img = Image.new("RGB", (4, 4), color=(1, 2, 3))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        return buf.getvalue()

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)

    override_event = visit_service.handle_manual_override(
        db, exit_camera, "abc123", "cámara caída", user.id, _photo()
    )
    visit = db.get(models.Visit, entry_event.visit_id)
    assert override_event.visit_id == visit.id
    assert visit.status == models.VisitStatus.EXITED
    assert "Override manual" in visit.anomaly_note
