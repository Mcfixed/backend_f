"""
Endpoints CRUD de usuarios.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    get_current_active_user,
    hash_password,
    require_empresa_access,
    require_roles,
)
from app.models.postgres.models import Usuario
from app.schemas.users import UserCreate, UserListResponse, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Usuarios"])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def crear_usuario(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("admin", "superadmin")),
):
    """Crear un nuevo usuario (admin o superadmin)."""
    # Verificar email único
    existing = await db.execute(select(Usuario).where(Usuario.email == body.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="El email ya está registrado")

    # Determinar empresa
    empresa_id = body.empresa_id
    if current_user.rol.nombre != "superadmin":
        empresa_id = current_user.empresa_id
    elif not empresa_id:
        empresa_id = current_user.empresa_id

    user = Usuario(
        email=body.email,
        nombre=body.nombre,
        apellido=body.apellido,
        password_hash=hash_password(body.password),
        empresa_id=empresa_id,
        rol_id=body.rol_id,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    return UserResponse(
        id=user.id,
        email=user.email,
        nombre=user.nombre,
        apellido=user.apellido,
        empresa_id=user.empresa_id,
        empresa_nombre=user.empresa.nombre if user.empresa else None,
        rol_id=user.rol_id,
        rol_nombre=user.rol.nombre if user.rol else None,
        activo=user.activo,
        fecha_creacion=user.fecha_creacion,
    )


@router.get("", response_model=UserListResponse)
async def listar_usuarios(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    buscar: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Listar usuarios de la empresa (paginado)."""
    query = select(Usuario)

    if current_user.rol.nombre != "superadmin":
        query = query.where(Usuario.empresa_id == current_user.empresa_id)

    if buscar:
        query = query.where(
            (Usuario.nombre.ilike(f"%{buscar}%"))
            | (Usuario.apellido.ilike(f"%{buscar}%"))
            | (Usuario.email.ilike(f"%{buscar}%"))
        )

    # Total
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    # Paginación
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    users = result.scalars().all()

    items = [
        UserResponse(
            id=u.id,
            email=u.email,
            nombre=u.nombre,
            apellido=u.apellido,
            empresa_id=u.empresa_id,
            empresa_nombre=u.empresa.nombre if u.empresa else None,
            rol_id=u.rol_id,
            rol_nombre=u.rol.nombre if u.rol else None,
            activo=u.activo,
            fecha_creacion=u.fecha_creacion,
        )
        for u in users
    ]

    return UserListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{user_id}", response_model=UserResponse)
async def obtener_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Obtener detalle de un usuario."""
    result = await db.execute(select(Usuario).where(Usuario.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    require_empresa_access(user.empresa_id, current_user)

    return UserResponse(
        id=user.id,
        email=user.email,
        nombre=user.nombre,
        apellido=user.apellido,
        empresa_id=user.empresa_id,
        empresa_nombre=user.empresa.nombre if user.empresa else None,
        rol_id=user.rol_id,
        rol_nombre=user.rol.nombre if user.rol else None,
        activo=user.activo,
        fecha_creacion=user.fecha_creacion,
    )


@router.put("/{user_id}", response_model=UserResponse)
async def actualizar_usuario(
    user_id: UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    """Actualizar un usuario (admin o el propio usuario)."""
    result = await db.execute(select(Usuario).where(Usuario.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # Solo admin puede editar otros usuarios
    is_self = str(current_user.id) == str(user_id)
    is_admin = current_user.rol.nombre in ("admin", "superadmin")
    if not is_self and not is_admin:
        raise HTTPException(status_code=403, detail="Sin permisos para editar este usuario")

    require_empresa_access(user.empresa_id, current_user)

    update_data = body.model_dump(exclude_unset=True)
    if "password" in update_data:
        user.password_hash = hash_password(update_data.pop("password"))

    for field, value in update_data.items():
        setattr(user, field, value)

    await db.commit()
    await db.refresh(user)

    return UserResponse(
        id=user.id,
        email=user.email,
        nombre=user.nombre,
        apellido=user.apellido,
        empresa_id=user.empresa_id,
        empresa_nombre=user.empresa.nombre if user.empresa else None,
        rol_id=user.rol_id,
        rol_nombre=user.rol.nombre if user.rol else None,
        activo=user.activo,
        fecha_creacion=user.fecha_creacion,
    )


@router.delete("/{user_id}")
async def desactivar_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_roles("admin", "superadmin")),
):
    """Desactivar un usuario (borrado lógico)."""
    result = await db.execute(select(Usuario).where(Usuario.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    require_empresa_access(user.empresa_id, current_user)

    user.activo = False
    await db.commit()

    return {"message": "Usuario desactivado exitosamente"}
