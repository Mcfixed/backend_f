"""Schemas de empresas (request/response)."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr


class EmpresaCreate(BaseModel):
    nombre: str
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[EmailStr] = None
    modulos_habilitados: List[str] = []


class EmpresaUpdate(BaseModel):
    nombre: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[EmailStr] = None
    activo: Optional[bool] = None


class EmpresaResponse(BaseModel):
    id: UUID
    nombre: str
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None
    fecha_creacion: datetime
    activo: bool
    modulos_habilitados: List[str] = []

    model_config = {"from_attributes": True}


class ModulosUpdate(BaseModel):
    modulos_habilitados: List[str]


class EmpresaListResponse(BaseModel):
    items: list[EmpresaResponse]
    total: int
