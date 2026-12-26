from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import models
from app.deps import get_current_user
from app.main import app
from app.services import visit_service
from app.services.settings_service import get_settings


@pytest.fixture
def operator(db):
    user = models.User(
        username="operador1",
        hashed_password="x",
        role=models.UserRole.OPERATOR,
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def auth_client(operator):
    app.dependency_overrides[get_current_user] = lambda: operator
    client = TestClient(app)
    yield client
    app.dependency_overrides.pop(get_current_user, None)


def _enable_pay_on_entry(db):
    setting = get_settings(db)
    setting.pay_on_entry_enabled = True
    db.commit()


# ---------- end_of_local_day ----------


def test_end_of_local_day_handles_timezone_offset():
    # 2026-01-01 02:00 UTC is still 2025-12-31 20:00 in America/Mexico_City
    # (UTC-6), so the end of *that* local day is 2026-01-01 05:59:59.999999Z.
    reference = datetime(2026, 1, 1, 2, 0, 0)
    end = visit_service.end_of_local_day(reference, "America/Mexico_City")
    assert end == datetime(2026, 1, 1, 5, 59, 59, 999999)


def test_end_of_local_day_falls_back_to_utc_for_unknown_timezone():
    reference = datetime(2026, 1, 1, 2, 0, 0)
    end = visit_service.end_of_local_day(reference, "Not/AZone")
    assert end == datetime(2026, 1, 1, 23, 59, 59, 999999)


# ---------- endpoint ----------


def test_pay_at_entry_rejected_when_feature_disabled(auth_client, db, entry_camera):
    event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    r = auth_client.post(f"/api/visits/{event.visit_id}/pay-at-entry", json={})
    assert r.status_code == 400


def test_pay_at_entry_marks_visit_and_creates_charge(auth_client, db, entry_camera):
    _enable_pay_on_entry(db)
    event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    setting = get_settings(db)

    r = auth_client.post(f"/api/visits/{event.visit_id}/pay-at-entry", json={"notes": "tarifa día"})
    assert r.status_code == 200
    body = r.json()
    assert body["paid_at_entry"] is True
    assert body["exit_authorized_until"] is not None
    assert body["expected_amount"] == setting.tariff_daily_cap_amount

    charge = db.query(models.TicketCharge).filter(models.TicketCharge.plate == "ABC123").one()
    # El monto siempre es el tope diario de la tarifa, no uno tipeado a mano —
    # así "pagar al llegar" y "pagar al salir tras quedarse todo el día" son
    # el mismo número.
    assert charge.amount == setting.tariff_daily_cap_amount
    assert charge.matched_visit_id == event.visit_id


def test_pay_at_entry_rejects_non_open_visit(auth_client, db, entry_camera, exit_camera):
    _enable_pay_on_entry(db)
    event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    visit_service.handle_detection(db, exit_camera, "abc123", 0.9, None, None)

    r = auth_client.post(f"/api/visits/{event.visit_id}/pay-at-entry", json={})
    assert r.status_code == 400


def test_pay_at_entry_rejects_double_payment(auth_client, db, entry_camera):
    _enable_pay_on_entry(db)
    event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    r1 = auth_client.post(f"/api/visits/{event.visit_id}/pay-at-entry", json={})
    assert r1.status_code == 200
    r2 = auth_client.post(f"/api/visits/{event.visit_id}/pay-at-entry", json={})
    assert r2.status_code == 400


# ---------- core requirement: re-entry is always a new visit/ticket ----------


def test_paid_at_entry_visit_returning_within_grace_window_is_a_new_visit(db, entry_camera, exit_camera):
    _enable_pay_on_entry(db)
    setting = get_settings(db)
    assert setting.reentry_threshold_minutes >= 5  # default grace window

    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    first_visit_id = entry_event.visit_id

    first_visit = db.get(models.Visit, first_visit_id)
    first_visit.paid_at_entry = True
    first_visit.exit_authorized_until = visit_service.end_of_local_day(datetime.utcnow(), setting.timezone)
    db.commit()

    exit_time = datetime.utcnow()
    visit_service.handle_detection(db, exit_camera, "abc123", 0.9, exit_time, None)

    # Re-enter a single minute later — well inside the default grace window —
    # and it must NOT be folded back into the same (already paid) visit.
    reentry_time = exit_time + timedelta(minutes=1)
    reentry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, reentry_time, None)

    assert reentry_event.outcome == models.DetectionOutcome.NEW_ENTRY
    assert reentry_event.visit_id != first_visit_id

    new_visit = db.get(models.Visit, reentry_event.visit_id)
    assert new_visit.paid_at_entry is False
    assert new_visit.ticket_number is not None
    assert new_visit.ticket_number != first_visit.ticket_number
