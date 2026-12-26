from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.services import visit_service


def test_display_unknown_camera_returns_404():
    client = TestClient(app)
    r = client.get("/api/public/display/999999")
    assert r.status_code == 404


def test_display_inactive_camera_returns_404(db, entry_camera):
    entry_camera.active = False
    db.commit()
    client = TestClient(app)
    r = client.get(f"/api/public/display/{entry_camera.id}")
    assert r.status_code == 404


def test_display_no_detections_yet_is_idle(db, entry_camera):
    client = TestClient(app)
    r = client.get(f"/api/public/display/{entry_camera.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["has_data"] is False
    assert body["camera_role"] == "ENTRY"


def test_display_shows_fresh_entry_detection(db, entry_camera):
    visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)

    client = TestClient(app)
    r = client.get(f"/api/public/display/{entry_camera.id}")
    body = r.json()
    assert body["has_data"] is True
    assert body["plate"] == "ABC123"
    assert body["entry_time"] is not None


def test_display_shows_exit_with_payment_status(db, entry_camera, exit_camera):
    from app.services.settings_service import get_settings

    setting = get_settings(db)
    setting.pay_on_entry_enabled = True
    db.commit()

    entry_event = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, None, None)
    from app import models

    visit = db.get(models.Visit, entry_event.visit_id)
    visit.paid_at_entry = True
    db.commit()

    visit_service.handle_detection(db, exit_camera, "abc123", 0.9, None, None)

    client = TestClient(app)
    r = client.get(f"/api/public/display/{exit_camera.id}")
    body = r.json()
    assert body["has_data"] is True
    assert body["camera_role"] == "EXIT"
    assert body["paid_at_entry"] is True
    assert body["exit_time"] is not None


def test_display_falls_back_to_idle_once_stale(db, entry_camera):
    old_time = datetime.utcnow() - timedelta(minutes=10)
    visit_service.handle_detection(db, entry_camera, "abc123", 0.9, old_time, None)

    client = TestClient(app)
    r = client.get(f"/api/public/display/{entry_camera.id}")
    body = r.json()
    assert body["has_data"] is False
