"""Parses the `SendAlarmData` push sent by a TGW ANPR camera (the VEHICLE
smart event, per TGW's IPC long-polling API) into plate detections that can
be fed straight into `visit_service.handle_detection`.

Per the camera's own API docs: once subscribed (SetSubscribe with
BASE_SUBSCRIBE), the camera itself POSTs this XML to a server address we
control whenever it reads a plate — no polling, no vendor SDK needed.
"""
import base64
from dataclasses import dataclass
from xml.etree import ElementTree as ET

TARGET_SNAPSHOT_IMAGE_KIND = "1"  # 0 = original full frame, 1 = per-vehicle target snapshot


@dataclass
class TgwPlateDetection:
    plate: str
    confidence: float  # normalized to 0-1, TGW reports PlateConfidence as 0-100
    vehicle_direct: str | None  # "approach" | "away" | "unknown", when present
    image_bytes: bytes | None


def _strip_namespace(root: ET.Element) -> None:
    for elem in root.iter():
        if "}" in elem.tag:
            elem.tag = elem.tag.split("}", 1)[1]


def parse_vehicle_alarm(xml_bytes: bytes) -> list[TgwPlateDetection]:
    """Returns one detection per per-vehicle target snapshot in the payload
    that carries a legible plate number. Ignores the shared "original frame"
    item (image=0) and any non-VEHICLE smart event (defensive, in case the
    same URL ever receives another subscribed event type).

    Raises xml.etree.ElementTree.ParseError if `xml_bytes` isn't valid XML.
    """
    root = ET.fromstring(xml_bytes)
    _strip_namespace(root)

    if root.findtext("smartType") != "VEHICLE":
        return []

    detections = []
    for item in root.findall("./listInfo/item"):
        if item.findtext("image") != TARGET_SNAPSHOT_IMAGE_KIND:
            continue

        plate = (item.findtext("plateNumber") or "").strip()
        if not plate:
            continue

        try:
            confidence = max(0.0, min(100.0, float(item.findtext("PlateConfidence") or "0"))) / 100.0
        except ValueError:
            confidence = 0.0

        image_bytes = None
        base64_data = item.findtext("./targetImageData/targetBase64Data")
        if base64_data:
            try:
                image_bytes = base64.b64decode(base64_data.strip())
            except (ValueError, TypeError):
                image_bytes = None

        detections.append(
            TgwPlateDetection(
                plate=plate,
                confidence=confidence,
                vehicle_direct=item.findtext("vehicleDirect"),
                image_bytes=image_bytes,
            )
        )

    return detections
