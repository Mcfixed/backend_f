"""
Endpoints CRUD de empresas (solo superadmin, excepto consulta propia).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user, require_roles
from app.models.postgres.models import Empresa
from app.schemas.empresas import (
    EmpresaCreate,
    EmpresaListResponse,
    EmpresaResponse,
    EmpresaUpdate,
    ModulosUpdate,
)

router = APIRouter(prefix="/empresas", tags=["Empresas"])


@router.get("", response_model=EmpresaListResponse)
async def listar_empresas(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("superadmin")),
):
    """Listar todas las empresas (solo superadmin)."""
    result = await db.execute(select(Empresa))
    empresas = result.scalars().all()
    total = len(empresas)

    return EmpresaListResponse(
        items=[EmpresaResponse.model_validate(e) for e in empresas],
        total=total,
    )


@router.post("", response_model=EmpresaResponse, status_code=status.HTTP_201_CREATED)
async def crear_empresa(
    body: EmpresaCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("superadmin")),
):
    """Crear una nueva empresa (solo superadmin)."""
    # Verificar nombre único
    existing = await db.execute(select(Empresa).where(Empresa.nombre == body.nombre))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ya existe una empresa con ese nombre")

    empresa = Empresa(
        nombre=body.nombre,
        direccion=body.direccion,
        telefono=body.telefono,
        email=body.email,
        modulos_habilitados=body.modulos_habilitados,
    )
    db.add(empresa)
    await db.commit()
    await db.refresh(empresa)

    return EmpresaResponse.model_validate(empresa)


@router.get("/{empresa_id}", response_model=EmpresaResponse)
async def obtener_empresa(
    empresa_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Obtener detalle de una empresa (superadmin o admin de esa empresa)."""
    result = await db.execute(select(Empresa).where(Empresa.id == empresa_id))
    empresa = result.scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    # Verificar acceso
    if current_user.rol.nombre != "superadmin" and str(current_user.empresa_id) != str(empresa_id):
        raise HTTPException(status_code=403, detail="Sin acceso a esta empresa")

    return EmpresaResponse.model_validate(empresa)


@router.put("/{empresa_id}", response_model=EmpresaResponse)
async def actualizar_empresa(
    empresa_id: UUID,
    body: EmpresaUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("superadmin")),
):
    """Actualizar una empresa (solo superadmin)."""
    result = await db.execute(select(Empresa).where(Empresa.id == empresa_id))
    empresa = result.scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    update_data = body.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(empresa, field, value)

    await db.commit()
    await db.refresh(empresa)

    return EmpresaResponse.model_validate(empresa)


@router.get("/{empresa_id}/modulos")
async def obtener_modulos(
    empresa_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Obtener módulos habilitados de una empresa."""
    result = await db.execute(select(Empresa).where(Empresa.id == empresa_id))
    empresa = result.scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    if current_user.rol.nombre != "superadmin" and str(current_user.empresa_id) != str(empresa_id):
        raise HTTPException(status_code=403, detail="Sin acceso a esta empresa")

    return {"modulos_habilitados": empresa.modulos_habilitados}


@router.put("/{empresa_id}/modulos")
async def actualizar_modulos(
    empresa_id: UUID,
    body: ModulosUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("superadmin")),
):
    """Activar/desactivar módulos de una empresa (solo superadmin)."""
    result = await db.execute(select(Empresa).where(Empresa.id == empresa_id))
    empresa = result.scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    empresa.modulos_habilitados = body.modulos_habilitados
    await db.commit()

    return {"message": "Módulos actualizados", "modulos_habilitados": empresa.modulos_habilitados}
