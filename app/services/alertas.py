"""
Servicio de alertas: creación, resolución y consulta en MongoDB.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.mongodb import get_mongodb

logger = logging.getLogger(__name__)


async def crear_alerta(
    devEui: str,
    tipo: str,
    empresa_id: UUID,
    data: Dict[str, Any],
    gateway_ids: List[str] = [],
    raw_packet_id: Optional[str] = None,
    timestamp: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Crea una nueva alerta en MongoDB y retorna el documento."""
    db = get_mongodb()
    alert_id = uuid4()
    now = timestamp or datetime.now(timezone.utc)

    doc = {
        "alert_id": str(alert_id),
        "devEui": devEui,
        "tipo": tipo,
        "timestamp": now,
        "data": data,
        "raw_packet_id": raw_packet_id,
        "resuelta": False,
        "resuelta_por": None,
        "resuelta_en": None,
        "empresa_id": str(empresa_id),
        "gateway_ids": gateway_ids,
    }

    result = await db["alerts"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    logger.info(f"Alerta creada: tipo={tipo}, devEui={devEui}, alert_id={alert_id}")
    return doc


async def resolver_alerta(
    alert_id: str,
    usuario_id: UUID,
    empresa_id: UUID,
) -> Optional[Dict[str, Any]]:
    """Marca una alerta como resuelta."""
    db = get_mongodb()
    now = datetime.now(timezone.utc)

    result = await db["alerts"].find_one_and_update(
        {
            "alert_id": alert_id,
            "empresa_id": str(empresa_id),
            "resuelta": False,
        },
        {
            "$set": {
                "resuelta": True,
                "resuelta_por": str(usuario_id),
                "resuelta_en": now,
            }
        },
        return_document=True,
    )

    if result:
        result["_id"] = str(result["_id"])
        logger.info(f"Alerta resuelta: alert_id={alert_id}, por={usuario_id}")
    return result


async def obtener_alertas(
    empresa_id: UUID,
    tipo: Optional[str] = None,
    resuelta: Optional[bool] = None,
    devEui: Optional[str] = None,
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[List[Dict[str, Any]], int]:
    """Obtiene alertas filtradas con paginación."""
    db = get_mongodb()
    query: Dict[str, Any] = {"empresa_id": str(empresa_id)}

    if tipo:
        query["tipo"] = tipo
    if resuelta is not None:
        query["resuelta"] = resuelta
    if devEui:
        query["devEui"] = devEui
    if fecha_inicio or fecha_fin:
        query["timestamp"] = {}
        if fecha_inicio:
            query["timestamp"]["$gte"] = fecha_inicio
        if fecha_fin:
            query["timestamp"]["$lte"] = fecha_fin

    total = await db["alerts"].count_documents(query)
    skip = (page - 1) * page_size

    cursor = db["alerts"].find(query).sort("timestamp", -1).skip(skip).limit(page_size)
    items = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        items.append(doc)

    return items, total


async def obtener_alertas_criticas_activas(empresa_id: UUID) -> List[Dict[str, Any]]:
    """Obtiene alertas críticas no resueltas con último track."""
    db = get_mongodb()
    query = {
        "empresa_id": str(empresa_id),
        "tipo": "critica",
        "resuelta": False,
    }

    items = []
    cursor = db["alerts"].find(query).sort("timestamp", -1)
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        # Obtener último track
        track = await db["alert_tracks"].find_one(
            {"alerta_id": doc["alert_id"]},
            sort=[("timestamp", -1)],
        )
        if track:
            track["_id"] = str(track["_id"])
            doc["ultimo_track"] = track
        items.append(doc)

    return items


async def obtener_ultimas_alertas(empresa_id: UUID, limit: int = 20) -> Dict[str, List]:
    """Obtiene últimas alertas agrupadas por tipo."""
    db = get_mongodb()
    resultado: Dict[str, List] = {
        "criticas": [],
        "movimiento": [],
        "desconexionGW": [],
        "subestacion": [],
    }

    for tipo, key in [
        ("critica", "criticas"),
        ("movimiento", "movimiento"),
        ("desconexionGW", "desconexionGW"),
        ("subestacion", "subestacion"),
    ]:
        cursor = (
            db["alerts"]
            .find({"empresa_id": str(empresa_id), "tipo": tipo})
            .sort("timestamp", -1)
            .limit(limit)
        )
        async for doc in cursor:
            doc["_id"] = str(doc["_id"])
            resultado[key].append(doc)

    return resultado


async def verificar_alerta_duplicada(
    devEui: str, tipo: str, minutos: int = 10
) -> bool:
    """Verifica si ya existe una alerta activa reciente del mismo tipo."""
    db = get_mongodb()
    desde = datetime.now(timezone.utc) - __import__("datetime").timedelta(minutes=minutos)

    count = await db["alerts"].count_documents({
        "devEui": devEui,
        "tipo": tipo,
        "resuelta": False,
        "timestamp": {"$gte": desde},
    })
    return count > 0


async def obtener_alerta_critica_activa(devEui: str) -> Optional[Dict[str, Any]]:
    """Obtiene la alerta crítica activa más reciente de un sensor."""
    db = get_mongodb()
    doc = await db["alerts"].find_one(
        {"devEui": devEui, "tipo": "critica", "resuelta": False},
        sort=[("timestamp", -1)],
    )
    if doc:
        doc["_id"] = str(doc["_id"])
    return doc


async def insertar_track_point(
    alerta_id: str,
    devEui: str,
    timestamp: datetime,
    latitud: float,
    longitud: float,
    battery: Any = None,
    rssi: Optional[float] = None,
    snr: Optional[float] = None,
    raw_packet_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Inserta un punto de seguimiento para una alerta crítica."""
    db = get_mongodb()
    doc = {
        "alerta_id": alerta_id,
        "devEui": devEui,
        "timestamp": timestamp,
        "latitud": latitud,
        "longitud": longitud,
        "battery": battery,
        "rssi": rssi,
        "snr": snr,
        "raw_packet_id": raw_packet_id,
    }
    result = await db["alert_tracks"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


async def obtener_track_points(alerta_id: str) -> List[Dict[str, Any]]:
    """Obtiene todos los puntos de track de una alerta."""
    db = get_mongodb()
    items = []
    cursor = db["alert_tracks"].find({"alerta_id": alerta_id}).sort("timestamp", 1)
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        items.append(doc)
    return items
