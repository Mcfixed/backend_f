"""
Schemas Pydantic para documentos MongoDB.
Usados para validación y serialización de raw_packets, alerts y alert_tracks.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ── Raw Packet (mensaje crudo de Node-RED) ────────────────────────
class RawPacketCreate(BaseModel):
    devEui: str
    time: datetime
    data: Dict[str, Any]  # JSON completo del mensaje
    empresa_id: Optional[UUID] = None
    processed: bool = False
    received_at: datetime = Field(default_factory=lambda: datetime.now())


class RawPacketResponse(BaseModel):
    id: str = Field(alias="_id")
    devEui: str
    time: datetime
    data: Dict[str, Any]
    empresa_id: Optional[str] = None
    processed: bool
    received_at: datetime

    model_config = {"populate_by_name": True}


# ── Alert ─────────────────────────────────────────────────────────
class AlertData(BaseModel):
    """Datos específicos según el tipo de alerta."""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    battery: Optional[Any] = None
    freeFallFlag: Optional[bool] = None
    motionFlag: Optional[bool] = None
    gatewayId: Optional[str] = None
    ultimo_mensaje: Optional[datetime] = None
    line1: Optional[str] = None
    line2: Optional[str] = None
    line3: Optional[str] = None
    line4: Optional[str] = None


class AlertCreate(BaseModel):
    alert_id: UUID
    devEui: str
    tipo: str  # 'movimiento', 'critica', 'desconexionGW', 'subestacion'
    timestamp: datetime
    data: AlertData
    raw_packet_id: Optional[str] = None
    resuelta: bool = False
    resuelta_por: Optional[UUID] = None
    resuelta_en: Optional[datetime] = None
    empresa_id: UUID
    gateway_ids: List[str] = []


class AlertResponse(BaseModel):
    id: str = Field(alias="_id")
    alert_id: str
    devEui: str
    tipo: str
    timestamp: datetime
    data: Dict[str, Any]
    resuelta: bool
    resuelta_por: Optional[str] = None
    resuelta_en: Optional[datetime] = None
    empresa_id: str
    gateway_ids: List[str] = []
    sensor_nombre: Optional[str] = None  # se llena en el endpoint

    model_config = {"populate_by_name": True}


# ── Alert Track (seguimiento de alerta crítica) ──────────────────
class AlertTrackCreate(BaseModel):
    alerta_id: UUID
    devEui: str
    timestamp: datetime
    latitud: float
    longitud: float
    battery: Optional[Any] = None
    rssi: Optional[float] = None
    snr: Optional[float] = None
    raw_packet_id: Optional[str] = None


class AlertTrackResponse(BaseModel):
    id: str = Field(alias="_id")
    alerta_id: str
    devEui: str
    timestamp: datetime
    latitud: float
    longitud: float
    battery: Optional[Any] = None
    rssi: Optional[float] = None
    snr: Optional[float] = None

    model_config = {"populate_by_name": True}
