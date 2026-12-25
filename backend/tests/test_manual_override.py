import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import models
from app.deps import get_current_user
from app.main import app
from app.services import visit_service


def _tiny_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (4, 4), color=(10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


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


# ---------- service layer ----------


def test_handle_manual_override_marks_visit_as_anomaly(db, entry_camera, operator):
    event = visit_service.handle_manual_override(
        db, entry_camera, "override1", "cámara no leyó la placa", operator.id, _tiny_jpeg_bytes()
    )

    assert event.outcome == models.DetectionOutcome.MANUAL_OVERRIDE
    assert event.operator_user_id == operator.id
    assert event.override_reason == "cámara no leyó la placa"
    assert event.photo_path is not None

    visit = db.get(models.Visit, event.visit_id)
    assert visit.anomaly is True
    assert "cámara no leyó la placa" in visit.anomaly_note
    assert visit.status == models.VisitStatus.OPEN


def test_handle_manual_override_rejects_general_camera(db, operator):
    camera = models.Camera(name="General", role=models.CameraRole.GENERAL)
    db.add(camera)
    db.commit()
    db.refresh(camera)

    with pytest.raises(ValueError):
        visit_service.handle_manual_override(db, camera, "abc123", "motivo", operator.id, _tiny_jpeg_bytes())


# ---------- endpoint ----------


@pytest.fixture
def auth_client(operator):
    app.dependency_overrides[get_current_user] = lambda: operator
    client = TestClient(app)
    yield client
    app.dependency_overrides.pop(get_current_user, None)


def test_manual_override_endpoint_requires_photo(auth_client, entry_camera):
    r = auth_client.post(
        "/api/events/manual-override",
        data={"camera_id": entry_camera.id, "plate": "abc123", "reason": "sin cámara"},
    )
    assert r.status_code == 422  # photo is a required UploadFile


def test_manual_override_endpoint_requires_reason(auth_client, entry_camera):
    r = auth_client.post(
        "/api/events/manual-override",
        data={"camera_id": entry_camera.id, "plate": "abc123", "reason": "x"},
        files={"photo": ("car.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r.status_code == 400


def test_manual_override_endpoint_creates_event(auth_client, entry_camera, db, operator):
    r = auth_client.post(
        "/api/events/manual-override",
        data={"camera_id": entry_camera.id, "plate": "abc123", "reason": "cámara desconectada"},
        files={"photo": ("car.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["outcome"] == "MANUAL_OVERRIDE"
    assert body["operator_username"] == operator.username
    assert body["override_reason"] == "cámara desconectada"

    visit = db.query(models.Visit).filter(models.Visit.plate == "ABC123").one()
    assert visit.anomaly is True
