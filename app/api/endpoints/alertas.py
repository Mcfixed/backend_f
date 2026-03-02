"""
Endpoints de alertas: listado, resolver, críticas activas, últimas alertas.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.mongodb import get_mongodb
from app.core.security import get_current_active_user, require_roles
from app.models.postgres.models import Sensor
from app.schemas.alertas import AlertaListResponse, AlertaResponse, AlertasUltimas
from app.services.alertas import (
    obtener_alertas,
    obtener_alertas_criticas_activas,
    obtener_ultimas_alertas,
    resolver_alerta,
)

router = APIRouter(prefix="/alertas", tags=["Alertas"])


@router.get("", response_model=AlertaListResponse)
async def listar_alertas(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tipo: Optional[str] = None,
    resuelta: Optional[bool] = None,
    devEui: Optional[str] = None,
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Listado global de alertas de la empresa."""
    empresa_id = current_user.empresa_id

    items, total = await obtener_alertas(
        empresa_id=empresa_id,
        tipo=tipo,
        resuelta=resuelta,
        devEui=devEui,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        page=page,
        page_size=page_size,
    )

    # Enriquecer con nombre del sensor
    for item in items:
        result = await db.execute(
            select(Sensor).where(Sensor.devEui == item.get("devEui"))
        )
        sensor = result.scalar_one_or_none()
        item["sensor_nombre"] = sensor.nombre if sensor else item.get("devEui")
        item["id"] = item.pop("_id", "")

    alert_responses = [AlertaResponse(**item) for item in items]
    return AlertaListResponse(
        items=alert_responses, total=total, page=page, page_size=page_size
    )


@router.put("/{alert_id}/resolver")
async def resolver_alerta_endpoint(
    alert_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("operador", "admin", "superadmin")),
):
    """Marcar una alerta como resuelta."""
    result = await resolver_alerta(
        alert_id=alert_id,
        usuario_id=current_user.id,
        empresa_id=current_user.empresa_id,
    )

    if not result:
        raise HTTPException(
            status_code=404,
            detail="Alerta no encontrada, ya resuelta, o no pertenece a tu empresa",
        )

    return {"message": "Alerta resuelta exitosamente", "alert_id": alert_id}


@router.get("/criticas/activas")
async def alertas_criticas_activas(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Alertas críticas no resueltas (para el mapa)."""
    items = await obtener_alertas_criticas_activas(current_user.empresa_id)

    # Enriquecer con nombre del sensor
    for item in items:
        result = await db.execute(
            select(Sensor).where(Sensor.devEui == item.get("devEui"))
        )
        sensor = result.scalar_one_or_none()
        item["sensor_nombre"] = sensor.nombre if sensor else item.get("devEui")

    return {"items": items, "total": len(items)}


@router.get("/ultimas")
async def ultimas_alertas(
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Últimas alertas agrupadas por tipo (para sidebar del dashboard)."""
    resultado = await obtener_ultimas_alertas(current_user.empresa_id, limit)

    # Enriquecer cada tipo
    for key in resultado:
        for item in resultado[key]:
            result = await db.execute(
                select(Sensor).where(Sensor.devEui == item.get("devEui"))
            )
            sensor = result.scalar_one_or_none()
            item["sensor_nombre"] = sensor.nombre if sensor else item.get("devEui")

    return resultado
