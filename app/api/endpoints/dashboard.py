"""
Endpoints del dashboard: mapa de calor, roles.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.mongodb import get_mongodb
from app.core.security import get_current_active_user
from app.models.postgres.models import Gateway, Rol

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/mapa-calor")
async def mapa_calor(
    limit: int = Query(500, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """
    Datos para mapa de calor de intensidad de señal.
    Retorna array de puntos con lat, lon, rssi, snr, gatewayId.
    """
    empresa_id = str(current_user.empresa_id)

    # Obtener gateways de la empresa con ubicación
    result = await db.execute(
        select(Gateway).where(
            Gateway.empresa_id == current_user.empresa_id,
            Gateway.activo == True,
        )
    )
    gateways = result.scalars().all()
    gw_locations = {
        gw.gateway_id_hex: {"lat": gw.latitud, "lon": gw.longitud, "nombre": gw.nombre}
        for gw in gateways
        if gw.latitud and gw.longitud
    }

    # Obtener últimos mensajes de MongoDB con información de señal
    mongo_db = get_mongodb()
    cursor = (
        mongo_db["raw_packets"]
        .find({"empresa_id": empresa_id})
        .sort("time", -1)
        .limit(limit)
    )

    puntos = []
    async for doc in cursor:
        rx_info = doc.get("data", {}).get("rxInfo", [])
        for rx in rx_info:
            gw_id = rx.get("gatewayId")

            # Intentar obtener ubicación del gateway o del rxInfo
            lat = None
            lon = None
            if gw_id and gw_id in gw_locations:
                lat = gw_locations[gw_id]["lat"]
                lon = gw_locations[gw_id]["lon"]
            elif rx.get("location"):
                lat = rx["location"].get("latitude")
                lon = rx["location"].get("longitude")

            if lat and lon:
                puntos.append({
                    "lat": lat,
                    "lon": lon,
                    "rssi": rx.get("rssi"),
                    "snr": rx.get("snr"),
                    "gatewayId": gw_id,
                })

    return {"puntos": puntos, "total": len(puntos)}


@router.get("/roles")
async def listar_roles(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Lista de roles disponibles."""
    result = await db.execute(select(Rol))
    roles = result.scalars().all()

    return {
        "items": [
            {"id": r.id, "nombre": r.nombre, "descripcion": r.descripcion}
            for r in roles
        ]
    }
