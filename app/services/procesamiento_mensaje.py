"""
Servicio principal de procesamiento de mensajes del webhook.
Lógica asíncrona que se ejecuta en BackgroundTasks.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.mongodb import get_mongodb
from app.models.postgres.models import Empresa, Gateway, Sensor
from app.services.alertas import (
    crear_alerta,
    insertar_track_point,
    obtener_alerta_critica_activa,
    verificar_alerta_duplicada,
)
from app.services.gateways import (
    actualizar_gateway_por_mensaje,
    registrar_relacion_sensor_gateway,
)
from app.api.websocket.manager import (
    emit_alerta_nueva,
    emit_punto_track_nuevo,
    emit_sensor_actualizado,
)

logger = logging.getLogger(__name__)


async def procesar_mensaje(raw_packet_id: str, payload: Dict[str, Any]) -> None:
    """
    Procesa un mensaje crudo recibido del webhook.
    Se ejecuta como BackgroundTask.
    """
    try:
        device_info = payload.get("deviceInfo", {})
        dev_eui = device_info.get("devEui")
        obj = payload.get("object", {})
        rx_info = payload.get("rxInfo", [])
        msg_time_str = payload.get("time")

        if not dev_eui:
            logger.warning(f"Mensaje sin devEui, ignorando: raw_packet_id={raw_packet_id}")
            return

        msg_time = datetime.now(timezone.utc)
        if msg_time_str:
            try:
                if isinstance(msg_time_str, str):
                    msg_time = datetime.fromisoformat(msg_time_str.replace("Z", "+00:00"))
                elif isinstance(msg_time_str, datetime):
                    msg_time = msg_time_str
            except Exception:
                pass

        # Abrir sesión de DB
        async with AsyncSessionLocal() as db:
            # 1. Buscar sensor en PostgreSQL
            result = await db.execute(
                select(Sensor).where(Sensor.devEui == dev_eui)
            )
            sensor = result.scalar_one_or_none()

            if not sensor:
                logger.warning(
                    f"Sensor desconocido: devEui={dev_eui}. "
                    "Registrando en dispositivos_desconocidos."
                )
                mongo_db = get_mongodb()
                await mongo_db["dispositivos_desconocidos"].insert_one({
                    "devEui": dev_eui,
                    "timestamp": msg_time,
                    "raw_packet_id": raw_packet_id,
                    "deviceInfo": device_info,
                })
                return

            empresa_id = sensor.empresa_id

            # 2. Actualizar ultimo_keepalive del sensor
            sensor.ultimo_keepalive = msg_time
            await db.commit()

            # 3. Extraer gateway IDs y actualizar gateways
            gateway_ids = []
            rssi_values = []
            snr_values = []

            for rx in rx_info:
                gw_id = rx.get("gatewayId")
                if gw_id:
                    gateway_ids.append(gw_id)
                    if rx.get("rssi") is not None:
                        rssi_values.append(rx["rssi"])
                    if rx.get("snr") is not None:
                        snr_values.append(rx["snr"])

                    # Actualizar gateway
                    gw = await actualizar_gateway_por_mensaje(db, gw_id, msg_time)
                    if gw:
                        await registrar_relacion_sensor_gateway(db, sensor.id, gw.id)

            avg_rssi = sum(rssi_values) / len(rssi_values) if rssi_values else None
            avg_snr = sum(snr_values) / len(snr_values) if snr_values else None

            # 4. Obtener empresa para verificar módulos
            emp_result = await db.execute(
                select(Empresa).where(Empresa.id == empresa_id)
            )
            empresa = emp_result.scalar_one_or_none()
            modulos = empresa.modulos_habilitados if empresa else []

            # 5. Generar alertas según flags
            free_fall = obj.get("freeFallFlag", False)
            motion = obj.get("motionFlag", False)
            lat = obj.get("latitude")
            lon = obj.get("longitude")
            battery = obj.get("battery")

            # --- Alerta crítica (freeFall) ---
            if free_fall:
                await _procesar_alerta_critica(
                    dev_eui=dev_eui,
                    empresa_id=empresa_id,
                    lat=lat,
                    lon=lon,
                    battery=battery,
                    obj=obj,
                    msg_time=msg_time,
                    gateway_ids=gateway_ids,
                    raw_packet_id=raw_packet_id,
                    avg_rssi=avg_rssi,
                    avg_snr=avg_snr,
                    sensor_nombre=sensor.nombre,
                )

            # --- Alerta de movimiento ---
            elif motion:
                await _procesar_alerta_movimiento(
                    dev_eui=dev_eui,
                    empresa_id=empresa_id,
                    obj=obj,
                    msg_time=msg_time,
                    gateway_ids=gateway_ids,
                    raw_packet_id=raw_packet_id,
                    sensor_nombre=sensor.nombre,
                )

            # --- Alerta de subestación ---
            if sensor.tipo == "subestacion" and "subestacion" in modulos:
                await _procesar_alerta_subestacion(
                    dev_eui=dev_eui,
                    empresa_id=empresa_id,
                    obj=obj,
                    msg_time=msg_time,
                    gateway_ids=gateway_ids,
                    raw_packet_id=raw_packet_id,
                    sensor_nombre=sensor.nombre,
                )

            # 6. Emitir actualización de sensor por Socket.IO
            await emit_sensor_actualizado(
                str(empresa_id),
                {
                    "sensor_id": str(sensor.id),
                    "devEui": dev_eui,
                    "nombre": sensor.nombre,
                    "ultimo_keepalive": msg_time.isoformat(),
                    "battery": battery,
                    "latitude": lat,
                    "longitude": lon,
                    "rssi": avg_rssi,
                    "snr": avg_snr,
                },
            )

            # 7. Marcar raw_packet como procesado
            mongo_db = get_mongodb()
            await mongo_db["raw_packets"].update_one(
                {"_id": raw_packet_id},
                {"$set": {"processed": True, "empresa_id": str(empresa_id)}},
            )

        logger.info(f"Mensaje procesado: devEui={dev_eui}, raw_packet_id={raw_packet_id}")

    except Exception as e:
        logger.error(f"Error procesando mensaje raw_packet_id={raw_packet_id}: {e}", exc_info=True)


async def _procesar_alerta_critica(
    dev_eui: str,
    empresa_id: UUID,
    lat: Optional[float],
    lon: Optional[float],
    battery: Any,
    obj: Dict,
    msg_time: datetime,
    gateway_ids: List[str],
    raw_packet_id: str,
    avg_rssi: Optional[float],
    avg_snr: Optional[float],
    sensor_nombre: str,
) -> None:
    """Procesa alerta crítica (freeFall)."""
    # Verificar si ya existe alerta activa reciente
    duplicada = await verificar_alerta_duplicada(
        dev_eui, "critica", settings.ALERTA_CRITICA_DEDUP_MINUTES
    )

    if not duplicada:
        # Crear nueva alerta
        alerta = await crear_alerta(
            devEui=dev_eui,
            tipo="critica",
            empresa_id=empresa_id,
            data={
                "latitude": lat,
                "longitude": lon,
                "battery": battery,
                "freeFallFlag": True,
            },
            gateway_ids=gateway_ids,
            raw_packet_id=raw_packet_id,
            timestamp=msg_time,
        )
        alerta["sensor_nombre"] = sensor_nombre
        await emit_alerta_nueva(str(empresa_id), alerta)

    # Insertar punto de track (siempre, incluso si es duplicada)
    alerta_activa = await obtener_alerta_critica_activa(dev_eui)
    if alerta_activa and lat is not None and lon is not None:
        punto = await insertar_track_point(
            alerta_id=alerta_activa["alert_id"],
            devEui=dev_eui,
            timestamp=msg_time,
            latitud=lat,
            longitud=lon,
            battery=battery,
            rssi=avg_rssi,
            snr=avg_snr,
            raw_packet_id=raw_packet_id,
        )
        await emit_punto_track_nuevo(
            str(empresa_id), alerta_activa["alert_id"], punto
        )


async def _procesar_alerta_movimiento(
    dev_eui: str,
    empresa_id: UUID,
    obj: Dict,
    msg_time: datetime,
    gateway_ids: List[str],
    raw_packet_id: str,
    sensor_nombre: str,
) -> None:
    """Procesa alerta de movimiento."""
    # Limitar a una por minuto
    duplicada = await verificar_alerta_duplicada(dev_eui, "movimiento", minutos=1)
    if not duplicada:
        alerta = await crear_alerta(
            devEui=dev_eui,
            tipo="movimiento",
            empresa_id=empresa_id,
            data={
                "motionFlag": True,
                "latitude": obj.get("latitude"),
                "longitude": obj.get("longitude"),
            },
            gateway_ids=gateway_ids,
            raw_packet_id=raw_packet_id,
            timestamp=msg_time,
        )
        alerta["sensor_nombre"] = sensor_nombre
        await emit_alerta_nueva(str(empresa_id), alerta)


async def _procesar_alerta_subestacion(
    dev_eui: str,
    empresa_id: UUID,
    obj: Dict,
    msg_time: datetime,
    gateway_ids: List[str],
    raw_packet_id: str,
    sensor_nombre: str,
) -> None:
    """Procesa cambio de estado en sensor de subestación."""
    # Extraer estados de las 4 líneas
    lineas_actuales = {
        "line1": obj.get("line1", "unknown"),
        "line2": obj.get("line2", "unknown"),
        "line3": obj.get("line3", "unknown"),
        "line4": obj.get("line4", "unknown"),
    }

    # Comparar con el último estado conocido en MongoDB
    mongo_db = get_mongodb()
    ultimo_estado = await mongo_db["sensor_estados"].find_one(
        {"devEui": dev_eui},
        sort=[("timestamp", -1)],
    )

    cambio = False
    if ultimo_estado:
        for key in ["line1", "line2", "line3", "line4"]:
            if ultimo_estado.get("estados", {}).get(key) != lineas_actuales[key]:
                cambio = True
                break
    else:
        cambio = True  # primer registro

    # Guardar estado actual
    await mongo_db["sensor_estados"].insert_one({
        "devEui": dev_eui,
        "timestamp": msg_time,
        "estados": lineas_actuales,
        "empresa_id": str(empresa_id),
    })

    # Generar alerta si hubo cambio
    if cambio:
        alerta = await crear_alerta(
            devEui=dev_eui,
            tipo="subestacion",
            empresa_id=empresa_id,
            data=lineas_actuales,
            gateway_ids=gateway_ids,
            raw_packet_id=raw_packet_id,
            timestamp=msg_time,
        )
        alerta["sensor_nombre"] = sensor_nombre
        await emit_alerta_nueva(str(empresa_id), alerta)
