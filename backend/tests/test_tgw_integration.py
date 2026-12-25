import base64
import io
from xml.etree.ElementTree import ParseError

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import models
from app.main import app
from app.services.tgw_integration import parse_vehicle_alarm


def _tiny_jpeg_base64() -> str:
    img = Image.new("RGB", (4, 4), color=(10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def _vehicle_alarm_xml(plate="ABC123", confidence=95, direct="approach", include_crop=True) -> bytes:
    crop_b64 = _tiny_jpeg_base64() if include_crop else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<config version="1.7" xmlns="http://www.ipc.com/ver10">
  <smartType type="openAlramObj">VEHICLE</smartType>
  <subscribeRelation type="subscribeOption">FEATURE_RESULT</subscribeRelation>
  <plateCount type="tint32">1</plateCount>
  <listInfo type="list" count="2">
    <item>
      <image type="tuint32">0</image>
      <vehicleId type="tuint32">0</vehicleId>
      <plateNumber type="string">123456</plateNumber>
      <PlateConfidence type="tuint32">0</PlateConfidence>
    </item>
    <item>
      <image type="tuint32">1</image>
      <vehicleId type="tuint32">17</vehicleId>
      <plateNumber type="string"><![CDATA[{plate}]]></plateNumber>
      <vehicleDirect type="vehicleDirectType">{direct}</vehicleDirect>
      <PlateConfidence type="tuint32">{confidence}</PlateConfidence>
      <targetImageData>
        <dataType type="uint32">0</dataType>
        <targetBase64Data type="string"><![CDATA[{crop_b64}]]></targetBase64Data>
      </targetImageData>
    </item>
  </listInfo>
</config>""".encode("utf-8")


# ---------- parser ----------


def test_parse_vehicle_alarm_extracts_target_snapshot_only():
    detections = parse_vehicle_alarm(_vehicle_alarm_xml(plate="ABC123", confidence=95, direct="approach"))
    assert len(detections) == 1
    detection = detections[0]
    assert detection.plate == "ABC123"
    assert detection.confidence == pytest.approx(0.95)
    assert detection.vehicle_direct == "approach"
    assert detection.image_bytes is not None
    Image.open(io.BytesIO(detection.image_bytes)).verify()


def test_parse_vehicle_alarm_ignores_non_vehicle_event():
    xml = b"""<?xml version="1.0"?><config xmlns="http://www.ipc.com/ver10">
    <smartType>MOTION</smartType></config>"""
    assert parse_vehicle_alarm(xml) == []


def test_parse_vehicle_alarm_rejects_garbage():
    with pytest.raises(ParseError):
        parse_vehicle_alarm(b"not xml at all <<<")


# ---------- endpoint ----------


@pytest.fixture
def tgw_camera(db):
    cam = models.Camera(name="TGW Entrada", role=models.CameraRole.ENTRY, webhook_token="test-secret-token")
    db.add(cam)
    db.commit()
    db.refresh(cam)
    return cam


def test_tgw_alarm_endpoint_rejects_wrong_token(tgw_camera):
    client = TestClient(app)
    r = client.post(f"/api/tgw/alarm/{tgw_camera.id}/wrong-token", content=_vehicle_alarm_xml())
    assert r.status_code == 404


def test_tgw_alarm_endpoint_rejects_malformed_xml(tgw_camera):
    client = TestClient(app)
    r = client.post(f"/api/tgw/alarm/{tgw_camera.id}/{tgw_camera.webhook_token}", content=b"<<not xml")
    assert r.status_code == 400


def test_tgw_alarm_endpoint_creates_visit_and_event(tgw_camera, db):
    client = TestClient(app)
    r = client.post(
        f"/api/tgw/alarm/{tgw_camera.id}/{tgw_camera.webhook_token}",
        content=_vehicle_alarm_xml(plate="XYZ987", confidence=88),
    )
    assert r.status_code == 200
    assert r.json()["processed"] == 1

    visit = db.query(models.Visit).filter(models.Visit.plate == "XYZ987").one()
    assert visit.status == models.VisitStatus.OPEN
    assert visit.ticket_number is not None

    event = db.query(models.DetectionEvent).filter(models.DetectionEvent.visit_id == visit.id).one()
    assert event.confidence == pytest.approx(0.88)
    assert event.outcome == models.DetectionOutcome.NEW_ENTRY
