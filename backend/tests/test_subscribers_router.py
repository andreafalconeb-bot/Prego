import pytest
from fastapi.testclient import TestClient

from app import models
from app.deps import get_current_user
from app.main import app


@pytest.fixture
def admin(db):
    user = models.User(username="admin1", hashed_password="x", role=models.UserRole.ADMIN, active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def auth_client(admin):
    app.dependency_overrides[get_current_user] = lambda: admin
    client = TestClient(app)
    yield client
    app.dependency_overrides.pop(get_current_user, None)


def test_create_group_and_add_plates(auth_client):
    r = auth_client.post("/api/subscriber-groups", json={"name": "Clínica XYZ", "spot_count": 4})
    assert r.status_code == 201
    group = r.json()
    assert group["occupied_count"] == 0

    r = auth_client.post(f"/api/subscriber-groups/{group['id']}/plates", json={"plate": "abc123"})
    assert r.status_code == 201
    body = r.json()
    assert body["plates"][0]["plate"] == "ABC123"


def test_cannot_add_same_active_plate_to_two_groups(auth_client):
    g1 = auth_client.post("/api/subscriber-groups", json={"name": "Grupo 1", "spot_count": 1}).json()
    g2 = auth_client.post("/api/subscriber-groups", json={"name": "Grupo 2", "spot_count": 1}).json()
    auth_client.post(f"/api/subscriber-groups/{g1['id']}/plates", json={"plate": "AAA111"})

    r = auth_client.post(f"/api/subscriber-groups/{g2['id']}/plates", json={"plate": "AAA111"})
    assert r.status_code == 409


def test_remove_plate(auth_client):
    group = auth_client.post("/api/subscriber-groups", json={"name": "Grupo", "spot_count": 1}).json()
    group = auth_client.post(f"/api/subscriber-groups/{group['id']}/plates", json={"plate": "AAA111"}).json()
    plate_id = group["plates"][0]["id"]

    r = auth_client.delete(f"/api/subscriber-groups/{group['id']}/plates/{plate_id}")
    assert r.status_code == 200
    assert r.json()["plates"] == []


def test_occupied_count_reflects_open_visits(auth_client, entry_camera):
    from app.services import visit_service

    group = auth_client.post("/api/subscriber-groups", json={"name": "Grupo", "spot_count": 2}).json()
    auth_client.post(f"/api/subscriber-groups/{group['id']}/plates", json={"plate": "AAA111"})
    auth_client.post(f"/api/subscriber-groups/{group['id']}/plates", json={"plate": "BBB222"})

    from app.database import SessionLocal

    db = SessionLocal()
    try:
        visit_service.handle_detection(db, entry_camera, "AAA111", 0.9, None, None)
    finally:
        db.close()

    r = auth_client.get("/api/subscriber-groups")
    body = r.json()[0]
    assert body["occupied_count"] == 1


def test_delete_group(auth_client):
    group = auth_client.post("/api/subscriber-groups", json={"name": "Grupo", "spot_count": 1}).json()
    r = auth_client.delete(f"/api/subscriber-groups/{group['id']}")
    assert r.status_code == 204
    assert auth_client.get("/api/subscriber-groups").json() == []


def test_non_admin_cannot_create_group(db):
    operator = models.User(username="op1", hashed_password="x", role=models.UserRole.OPERATOR, active=True)
    db.add(operator)
    db.commit()
    db.refresh(operator)

    app.dependency_overrides[get_current_user] = lambda: operator
    try:
        client = TestClient(app)
        r = client.post("/api/subscriber-groups", json={"name": "Grupo", "spot_count": 1})
        assert r.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
