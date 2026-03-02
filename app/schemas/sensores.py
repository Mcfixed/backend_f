"""Schemas de sensores (request/response)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel


class SensorCreate(BaseModel):
    devEui: str
    nombre: str
    tipo: str  # 'gps_fall', 'gateway', 'subestacion'
    empresa_id: Optional[UUID] = None  # solo superadmin
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    config: Dict[str, Any] = {}


class SensorUpdate(BaseModel):
    nombre: Optional[str] = None
    tipo: Optional[str] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    config: Optional[Dict[str, Any]] = None
    activo: Optional[bool] = None


class SensorResponse(BaseModel):
    id: UUID
    devEui: str
    nombre: str
    tipo: str
    empresa_id: UUID
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    config: Dict[str, Any] = {}
    ultimo_keepalive: Optional[datetime] = None
    activo: bool
    fecha_creacion: datetime
    # Datos enriquecidos desde MongoDB
    ultima_alerta: Optional[Dict[str, Any]] = None
    battery: Optional[Any] = None

    model_config = {"from_attributes": True}


class SensorListResponse(BaseModel):
    items: list[SensorResponse]
    total: int
    page: int
    page_size: int


class SensorEstadisticas(BaseModel):
    """Series temporales para gráficas."""
    timestamps: List[datetime]
    rssi: List[Optional[float]]
    snr: List[Optional[float]]
    battery: List[Optional[Any]]


class GatewayCreate(BaseModel):
    sensor_id: Optional[UUID] = None  # si ya existe el sensor
    devEui: Optional[str] = None
    gateway_id_hex: str
    nombre: str
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    empresa_id: Optional[UUID] = None


class GatewayResponse(BaseModel):
    id: UUID
    sensor_id: UUID
    gateway_id_hex: str
    nombre: str
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    empresa_id: UUID
    activo: bool
    ultimo_mensaje: Optional[datetime] = None

    model_config = {"from_attributes": True}


class GatewayListResponse(BaseModel):
    items: list[GatewayResponse]
    total: int


class GatewaySensorAsociado(BaseModel):
    sensor_id: UUID
    sensor_nombre: str
    devEui: str
    ultima_comunicacion: Optional[datetime] = None
