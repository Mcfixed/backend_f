"""Schemas de alertas (request/response)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel


class AlertaResponse(BaseModel):
    id: str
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
    sensor_nombre: Optional[str] = None


class AlertaListResponse(BaseModel):
    items: list[AlertaResponse]
    total: int
    page: int
    page_size: int


class AlertaResolverRequest(BaseModel):
    """Body para resolver una alerta."""
    pass  # el usuario se extrae del token


class AlertaCriticaActiva(BaseModel):
    id: str
    alert_id: str
    devEui: str
    timestamp: datetime
    data: Dict[str, Any]
    sensor_nombre: Optional[str] = None
    ultimo_track: Optional[Dict[str, Any]] = None  # último punto del track


class AlertasUltimas(BaseModel):
    criticas: List[AlertaResponse]
    movimiento: List[AlertaResponse]
    desconexionGW: List[AlertaResponse]
    subestacion: List[AlertaResponse]
