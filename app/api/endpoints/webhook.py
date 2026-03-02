"""
Endpoint webhook de Node-RED.
Recibe mensajes de sensores LoRaWAN y los procesa en background.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, status

from app.core.config import settings
from app.core.mongodb import get_mongodb
from app.schemas.webhook import WebhookPayload
from app.services.procesamiento_mensaje import procesar_mensaje

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook", tags=["Webhook"])


@router.post("/node-red", status_code=status.HTTP_202_ACCEPTED)
async def recibir_mensaje_node_red(
    payload: WebhookPayload,
    background_tasks: BackgroundTasks,
    x_webhook_secret: str = Header(..., alias="X-Webhook-Secret"),
):
    """
    Recibe mensajes desde Node-RED.
    Protegido con clave secreta en header.
    El procesamiento se hace en background.
    """
    # Verificar clave secreta
    if x_webhook_secret != settings.WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clave de webhook inválida",
        )

    # Extraer devEui
    dev_eui = None
    if payload.deviceInfo:
        dev_eui = payload.deviceInfo.devEui

    if not dev_eui:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El mensaje no contiene deviceInfo.devEui",
        )

    # Guardar mensaje crudo en MongoDB
    mongo_db = get_mongodb()
    raw_doc = {
        "devEui": dev_eui,
        "time": payload.time or datetime.now(timezone.utc),
        "data": payload.model_dump(mode="json"),
        "processed": False,
        "received_at": datetime.now(timezone.utc),
    }
    result = await mongo_db["raw_packets"].insert_one(raw_doc)
    raw_packet_id = str(result.inserted_id)

    # Procesar en background
    background_tasks.add_task(
        procesar_mensaje,
        raw_packet_id=raw_packet_id,
        payload=payload.model_dump(mode="json"),
    )

    logger.info(f"Mensaje recibido de Node-RED: devEui={dev_eui}, raw_id={raw_packet_id}")

    return {
        "status": "accepted",
        "raw_packet_id": raw_packet_id,
        "devEui": dev_eui,
    }
