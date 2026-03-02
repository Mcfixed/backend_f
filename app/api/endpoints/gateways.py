"""
Endpoints de gateways: listado, detalle, estadísticas, sensores asociados.
"""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.mongodb import get_mongodb
from app.core.security import get_current_active_user, require_empresa_access
from app.models.postgres.models import Gateway, Sensor, SensorGatewayRel
from app.schemas.sensores import GatewayListResponse, GatewayResponse, GatewaySensorAsociado

router = APIRouter(prefix="/gateways", tags=["Gateways"])


@router.get("", response_model=GatewayListResponse)
async def listar_gateways(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Lista de gateways de la empresa."""
    query = select(Gateway)

    if current_user.rol.nombre != "superadmin":
        query = query.where(Gateway.empresa_id == current_user.empresa_id)

    result = await db.execute(query)
    gateways = result.scalars().all()

    items = [GatewayResponse.model_validate(gw) for gw in gateways]
    return GatewayListResponse(items=items, total=len(items))


@router.get("/{gateway_id}", response_model=GatewayResponse)
async def obtener_gateway(
    gateway_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Detalle de un gateway."""
    result = await db.execute(select(Gateway).where(Gateway.id == gateway_id))
    gw = result.scalar_one_or_none()
    if not gw:
        raise HTTPException(status_code=404, detail="Gateway no encontrado")

    require_empresa_access(gw.empresa_id, current_user)
    return GatewayResponse.model_validate(gw)


@router.get("/{gateway_id}/estadisticas")
async def estadisticas_gateway(
    gateway_id: UUID,
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Estadísticas de mensajes recibidos por el gateway (RSSI/SNR promedio por día)."""
    result = await db.execute(select(Gateway).where(Gateway.id == gateway_id))
    gw = result.scalar_one_or_none()
    if not gw:
        raise HTTPException(status_code=404, detail="Gateway no encontrado")

    require_empresa_access(gw.empresa_id, current_user)

    mongo_db = get_mongodb()

    # Buscar en raw_packets donde el gateway aparece en rxInfo
    match_stage: Dict[str, Any] = {
        "data.rxInfo.gatewayId": gw.gateway_id_hex,
    }
    if fecha_inicio or fecha_fin:
        match_stage["time"] = {}
        if fecha_inicio:
            match_stage["time"]["$gte"] = fecha_inicio
        if fecha_fin:
            match_stage["time"]["$lte"] = fecha_fin

    pipeline = [
        {"$match": match_stage},
        {"$unwind": "$data.rxInfo"},
        {"$match": {"data.rxInfo.gatewayId": gw.gateway_id_hex}},
        {
            "$group": {
                "_id": {
                    "$dateToString": {"format": "%Y-%m-%d", "date": "$time"}
                },
                "avg_rssi": {"$avg": "$data.rxInfo.rssi"},
                "avg_snr": {"$avg": "$data.rxInfo.snr"},
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"_id": 1}},
    ]

    cursor = mongo_db["raw_packets"].aggregate(pipeline)
    stats = []
    async for doc in cursor:
        stats.append({
            "fecha": doc["_id"],
            "avg_rssi": round(doc["avg_rssi"], 2) if doc["avg_rssi"] else None,
            "avg_snr": round(doc["avg_snr"], 2) if doc["avg_snr"] else None,
            "mensajes": doc["count"],
        })

    return {"gateway_id": str(gateway_id), "estadisticas": stats}


@router.get("/{gateway_id}/sensores-asociados")
async def sensores_asociados(
    gateway_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Sensores que han enviado datos a este gateway."""
    result = await db.execute(select(Gateway).where(Gateway.id == gateway_id))
    gw = result.scalar_one_or_none()
    if not gw:
        raise HTTPException(status_code=404, detail="Gateway no encontrado")

    require_empresa_access(gw.empresa_id, current_user)

    # Obtener relaciones
    rels_result = await db.execute(
        select(SensorGatewayRel)
        .options(selectinload(SensorGatewayRel.sensor))
        .where(SensorGatewayRel.gateway_id == gateway_id)
        .order_by(SensorGatewayRel.ultima_comunicacion.desc())
    )
    rels = rels_result.scalars().all()

    items = [
        GatewaySensorAsociado(
            sensor_id=rel.sensor.id,
            sensor_nombre=rel.sensor.nombre,
            devEui=rel.sensor.devEui,
            ultima_comunicacion=rel.ultima_comunicacion,
        )
        for rel in rels if rel.sensor
    ]

    return {"items": items, "total": len(items)}
