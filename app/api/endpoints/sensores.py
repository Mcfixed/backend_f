"""
Endpoints de sensores: CRUD, estadísticas, historial, alertas, tracks.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.mongodb import get_mongodb
from app.core.security import (
    get_current_active_user,
    require_empresa_access,
    require_roles,
)
from app.models.postgres.models import Sensor
from app.schemas.sensores import (
    SensorCreate,
    SensorEstadisticas,
    SensorListResponse,
    SensorResponse,
    SensorUpdate,
)
from app.services.alertas import obtener_alertas, obtener_track_points

router = APIRouter(prefix="/sensores", tags=["Sensores"])


def _sensor_to_response(sensor: Sensor, extra: dict = None) -> SensorResponse:
    data = SensorResponse(
        id=sensor.id,
        devEui=sensor.devEui,
        nombre=sensor.nombre,
        tipo=sensor.tipo,
        empresa_id=sensor.empresa_id,
        latitud=sensor.latitud,
        longitud=sensor.longitud,
        config=sensor.config or {},
        ultimo_keepalive=sensor.ultimo_keepalive,
        activo=sensor.activo,
        fecha_creacion=sensor.fecha_creacion,
    )
    if extra:
        data.ultima_alerta = extra.get("ultima_alerta")
        data.battery = extra.get("battery")
    return data


@router.get("", response_model=SensorListResponse)
async def listar_sensores(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tipo: Optional[str] = None,
    activo: Optional[bool] = None,
    buscar: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Lista paginada de sensores de la empresa del usuario."""
    query = select(Sensor)

    if current_user.rol.nombre != "superadmin":
        query = query.where(Sensor.empresa_id == current_user.empresa_id)

    if tipo:
        query = query.where(Sensor.tipo == tipo)
    if activo is not None:
        query = query.where(Sensor.activo == activo)
    if buscar:
        query = query.where(
            (Sensor.nombre.ilike(f"%{buscar}%")) | (Sensor.devEui.ilike(f"%{buscar}%"))
        )

    # Total
    count_q = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_q)).scalar() or 0

    # Paginación
    result = await db.execute(
        query.order_by(Sensor.nombre).offset((page - 1) * page_size).limit(page_size)
    )
    sensores = result.scalars().all()

    # Enriquecer con datos de MongoDB
    mongo_db = get_mongodb()
    items = []
    for s in sensores:
        extra = {}
        # Última alerta
        last_alert = await mongo_db["alerts"].find_one(
            {"devEui": s.devEui}, sort=[("timestamp", -1)]
        )
        if last_alert:
            last_alert["_id"] = str(last_alert["_id"])
            extra["ultima_alerta"] = last_alert
        # Último battery
        last_packet = await mongo_db["raw_packets"].find_one(
            {"devEui": s.devEui}, sort=[("time", -1)]
        )
        if last_packet and last_packet.get("data", {}).get("object"):
            extra["battery"] = last_packet["data"]["object"].get("battery")
        items.append(_sensor_to_response(s, extra))

    return SensorListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{sensor_id}", response_model=SensorResponse)
async def obtener_sensor(
    sensor_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Detalle completo del sensor."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    mongo_db = get_mongodb()
    extra = {}
    last_alert = await mongo_db["alerts"].find_one(
        {"devEui": sensor.devEui}, sort=[("timestamp", -1)]
    )
    if last_alert:
        last_alert["_id"] = str(last_alert["_id"])
        extra["ultima_alerta"] = last_alert

    last_packet = await mongo_db["raw_packets"].find_one(
        {"devEui": sensor.devEui}, sort=[("time", -1)]
    )
    if last_packet and last_packet.get("data", {}).get("object"):
        extra["battery"] = last_packet["data"]["object"].get("battery")

    return _sensor_to_response(sensor, extra)


@router.post("", response_model=SensorResponse, status_code=status.HTTP_201_CREATED)
async def crear_sensor(
    body: SensorCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("admin", "superadmin")),
):
    """Crear un nuevo sensor."""
    # Verificar devEui único
    existing = await db.execute(select(Sensor).where(Sensor.devEui == body.devEui))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ya existe un sensor con ese devEui")

    empresa_id = body.empresa_id
    if current_user.rol.nombre != "superadmin":
        empresa_id = current_user.empresa_id
    elif not empresa_id:
        empresa_id = current_user.empresa_id

    if body.tipo not in ("gps_fall", "gateway", "subestacion"):
        raise HTTPException(status_code=400, detail="Tipo de sensor inválido")

    sensor = Sensor(
        devEui=body.devEui,
        nombre=body.nombre,
        tipo=body.tipo,
        empresa_id=empresa_id,
        latitud=body.latitud,
        longitud=body.longitud,
        config=body.config,
    )
    db.add(sensor)
    await db.commit()
    await db.refresh(sensor)

    return _sensor_to_response(sensor)


@router.put("/{sensor_id}", response_model=SensorResponse)
async def actualizar_sensor(
    sensor_id: UUID,
    body: SensorUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("admin", "superadmin")),
):
    """Actualizar un sensor."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    update_data = body.model_dump(exclude_unset=True)
    if "tipo" in update_data and update_data["tipo"] not in ("gps_fall", "gateway", "subestacion"):
        raise HTTPException(status_code=400, detail="Tipo de sensor inválido")

    for field, value in update_data.items():
        setattr(sensor, field, value)

    await db.commit()
    await db.refresh(sensor)

    return _sensor_to_response(sensor)


@router.delete("/{sensor_id}")
async def desactivar_sensor(
    sensor_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("admin", "superadmin")),
):
    """Desactivar un sensor (borrado lógico)."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)
    sensor.activo = False
    await db.commit()

    return {"message": "Sensor desactivado exitosamente"}


@router.get("/{sensor_id}/estadisticas", response_model=SensorEstadisticas)
async def estadisticas_sensor(
    sensor_id: UUID,
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Estadísticas del sensor: series temporales de RSSI, SNR, batería."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    mongo_db = get_mongodb()
    query: Dict[str, Any] = {"devEui": sensor.devEui}
    if fecha_inicio or fecha_fin:
        query["time"] = {}
        if fecha_inicio:
            query["time"]["$gte"] = fecha_inicio
        if fecha_fin:
            query["time"]["$lte"] = fecha_fin

    cursor = mongo_db["raw_packets"].find(query).sort("time", 1).limit(500)

    timestamps = []
    rssi_list = []
    snr_list = []
    battery_list = []

    async for doc in cursor:
        timestamps.append(doc.get("time"))
        rx_info = doc.get("data", {}).get("rxInfo", [])
        if rx_info:
            avg_rssi = sum(r.get("rssi", 0) for r in rx_info) / len(rx_info)
            avg_snr = sum(r.get("snr", 0) for r in rx_info) / len(rx_info)
            rssi_list.append(avg_rssi)
            snr_list.append(avg_snr)
        else:
            rssi_list.append(None)
            snr_list.append(None)
        obj = doc.get("data", {}).get("object", {})
        battery_list.append(obj.get("battery"))

    return SensorEstadisticas(
        timestamps=timestamps,
        rssi=rssi_list,
        snr=snr_list,
        battery=battery_list,
    )


@router.get("/{sensor_id}/historial")
async def historial_sensor(
    sensor_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Historial de mensajes crudos del sensor."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    mongo_db = get_mongodb()
    query: Dict[str, Any] = {"devEui": sensor.devEui}
    if fecha_inicio or fecha_fin:
        query["time"] = {}
        if fecha_inicio:
            query["time"]["$gte"] = fecha_inicio
        if fecha_fin:
            query["time"]["$lte"] = fecha_fin

    total = await mongo_db["raw_packets"].count_documents(query)
    skip = (page - 1) * page_size

    cursor = mongo_db["raw_packets"].find(query).sort("time", -1).skip(skip).limit(page_size)
    items = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        items.append(doc)

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{sensor_id}/alertas")
async def alertas_sensor(
    sensor_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tipo: Optional[str] = None,
    fecha_inicio: Optional[datetime] = None,
    fecha_fin: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Alertas del sensor."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    items, total = await obtener_alertas(
        empresa_id=sensor.empresa_id,
        devEui=sensor.devEui,
        tipo=tipo,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        page=page,
        page_size=page_size,
    )

    # Enriquecer con nombre del sensor
    for item in items:
        item["sensor_nombre"] = sensor.nombre

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{sensor_id}/track/{alerta_id}")
async def track_alerta(
    sensor_id: UUID,
    alerta_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Puntos de seguimiento de una alerta crítica."""
    result = await db.execute(select(Sensor).where(Sensor.id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor no encontrado")

    require_empresa_access(sensor.empresa_id, current_user)

    points = await obtener_track_points(alerta_id)
    return {"points": points, "total": len(points)}
