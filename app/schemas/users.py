"""Schemas de usuarios (request/response)."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr


class UserCreate(BaseModel):
    email: EmailStr
    nombre: str
    apellido: str
    password: str
    rol_id: int
    empresa_id: Optional[UUID] = None  # solo superadmin puede asignar otra empresa


class UserUpdate(BaseModel):
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    email: Optional[EmailStr] = None
    rol_id: Optional[int] = None
    activo: Optional[bool] = None
    password: Optional[str] = None


class UserResponse(BaseModel):
    id: UUID
    email: str
    nombre: str
    apellido: str
    empresa_id: UUID
    empresa_nombre: Optional[str] = None
    rol_id: int
    rol_nombre: Optional[str] = None
    activo: bool
    fecha_creacion: datetime

    model_config = {"from_attributes": True}


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    page: int
    page_size: int
