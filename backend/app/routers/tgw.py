import hmac
import logging
from xml.etree.ElementTree import ParseError

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import visit_service
from ..services.tgw_integration import parse_vehicle_alarm

router = APIRouter(prefix="/api/tgw", tags=["tgw"])
logger = logging.getLogger("parking.tgw")


@router.post("/alarm/{camera_id}/{token}")
async def tgw_alarm(
    camera_id: int,
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Receives a TGW ANPR camera's `SendAlarmData` push (configured on the
    camera itself via its SetSubscribe call, pointed at this URL) and feeds
    each plate read into the normal entry/exit/re-entry pipeline.

    Authenticated with a per-camera secret embedded in the URL instead of a
    user session, since the caller is the camera, not a logged-in operator.
    """
    camera = db.get(models.Camera, camera_id)
    if camera is None or not camera.webhook_token or not hmac.compare_digest(camera.webhook_token, token):
        raise HTTPException(status_code=404, detail="Cámara no encontrada")
    if not camera.active:
        raise HTTPException(status_code=400, detail="La cámara está inactiva")

    body = await request.body()
    try:
        detections = parse_vehicle_alarm(body)
    except ParseError:
        raise HTTPException(status_code=400, detail="XML de alarma inválido")

    processed = 0
    for detection in detections:
        try:
            visit_service.handle_detection(
                db, camera, detection.plate, detection.confidence, None, detection.image_bytes
            )
            processed += 1
        except ValueError as exc:
            logger.warning("Detección TGW descartada (cámara %s): %s", camera_id, exc)

    return {"status": "ok", "processed": processed}
