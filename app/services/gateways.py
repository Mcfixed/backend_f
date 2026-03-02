"""
Servicio de gateways: actualización y detección de desconexión.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.mongodb import get_mongodb
from app.models.postgres.models import Gateway, Sensor, SensorGatewayRel
from app.services.alertas import crear_alerta

logger = logging.getLogger(__name__)


async def actualizar_gateway_por_mensaje(
    db: AsyncSession,
    gateway_id_hex: str,
    timestamp: datetime,
) -> Optional[Gateway]:
    """
    Actualiza el ultimo_mensaje de un gateway cuando aparece en rxInfo.
    Retorna el gateway si existe.
    """
    result = await db.execute(
        select(Gateway).where(Gateway.gateway_id_hex == gateway_id_hex)
    )
    gw = result.scalar_one_or_none()

    if gw:
        gw.ultimo_mensaje = timestamp
        await db.commit()
        logger.debug(f"Gateway {gateway_id_hex} actualizado: ultimo_mensaje={timestamp}")
    return gw


async def registrar_relacion_sensor_gateway(
    db: AsyncSession,
    sensor_id: UUID,
    gateway_id: UUID,
) -> None:
    """Registra o actualiza la relación sensor-gateway."""
    result = await db.execute(
        select(SensorGatewayRel).where(
            SensorGatewayRel.sensor_id == sensor_id,
            SensorGatewayRel.gateway_id == gateway_id,
        )
    )
    rel = result.scalar_one_or_none()

    if rel:
        rel.ultima_comunicacion = datetime.now(timezone.utc)
    else:
        rel = SensorGatewayRel(
            sensor_id=sensor_id,
            gateway_id=gateway_id,
        )
        db.add(rel)

    await db.commit()


async def detectar_gateways_desconectados(db: AsyncSession) -> List[dict]:
    """
    Detecta gateways que no han enviado mensajes en los últimos X minutos.
    Genera alertas de tipo 'desconexionGW'.
    Retorna lista de alertas generadas.
    """
    umbral = datetime.now(timezone.utc) - timedelta(minutes=settings.GATEWAY_OFFLINE_MINUTES)

    result = await db.execute(
        select(Gateway).where(
            Gateway.activo == True,
            Gateway.ultimo_mensaje != None,
            Gateway.ultimo_mensaje < umbral,
        )
    )
    gateways_offline = result.scalars().all()
    alertas_generadas = []

    for gw in gateways_offline:
        # Verificar si ya hay alerta activa para este gateway
        mongo_db = get_mongodb()
        existing = await mongo_db["alerts"].find_one({
            "tipo": "desconexionGW",
            "resuelta": False,
            "data.gatewayId": gw.gateway_id_hex,
        })

        if not existing:
            alerta = await crear_alerta(
                devEui=gw.gateway_id_hex,
                tipo="desconexionGW",
                empresa_id=gw.empresa_id,
                data={
                    "gatewayId": gw.gateway_id_hex,
                    "nombre": gw.nombre,
                    "ultimo_mensaje": gw.ultimo_mensaje.isoformat() if gw.ultimo_mensaje else None,
                },
            )
            alertas_generadas.append(alerta)
            logger.warning(f"Gateway desconectado: {gw.gateway_id_hex} ({gw.nombre})")

    return alertas_generadas
