"""Schemas para el webhook de Node-RED."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class RxInfoItem(BaseModel):
    gatewayId: Optional[str] = None
    rssi: Optional[int] = None
    snr: Optional[float] = None
    location: Optional[Dict[str, Any]] = None


class DeviceInfo(BaseModel):
    devEui: Optional[str] = None
    deviceName: Optional[str] = None
    applicationId: Optional[str] = None
    applicationName: Optional[str] = None
    tenantId: Optional[str] = None
    tenantName: Optional[str] = None
    deviceProfileId: Optional[str] = None
    deviceProfileName: Optional[str] = None
    tags: Optional[Dict[str, Any]] = None


class WebhookPayload(BaseModel):
    """Payload completo del webhook de Node-RED (ChirpStack)."""
    deduplicationId: Optional[str] = None
    time: Optional[datetime] = None
    deviceInfo: Optional[DeviceInfo] = None
    devAddr: Optional[str] = None
    adr: Optional[bool] = None
    dr: Optional[int] = None
    fCnt: Optional[int] = None
    fPort: Optional[int] = None
    confirmed: Optional[bool] = None
    data: Optional[str] = None  # base64 encoded
    object: Optional[Dict[str, Any]] = None  # datos decodificados del sensor
    rxInfo: Optional[List[RxInfoItem]] = None
    txInfo: Optional[Dict[str, Any]] = None

    model_config = {"extra": "allow"}
