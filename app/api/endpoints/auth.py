"""
Endpoints de autenticación: login, refresh, logout, me.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_active_user,
    hash_password,
    verify_password,
)
from app.models.postgres.models import RefreshToken, Usuario
from app.schemas.auth import (
    AccessTokenResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenResponse,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Iniciar sesión con email y contraseña."""
    result = await db.execute(
        select(Usuario).where(Usuario.email == body.email, Usuario.activo == True)
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )

    # Crear tokens
    token_data = {
        "sub": str(user.id),
        "email": user.email,
        "empresa_id": str(user.empresa_id),
        "rol": user.rol.nombre if user.rol else "operador",
    }
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    # Guardar refresh token en DB
    rt = RefreshToken(
        usuario_id=user.id,
        token=refresh_token,
        expira=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(rt)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/refresh", response_model=AccessTokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """Renovar access token usando refresh token."""
    payload = decode_token(body.refresh_token)

    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Token de tipo incorrecto")

    # Verificar que el refresh token existe y no fue revocado
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token == body.refresh_token,
            RefreshToken.revocado == False,
        )
    )
    rt = result.scalar_one_or_none()
    if not rt:
        raise HTTPException(status_code=401, detail="Refresh token inválido o revocado")

    # Verificar que no expiró
    if rt.expira < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Refresh token expirado")

    # Crear nuevo access token
    token_data = {
        "sub": payload["sub"],
        "email": payload.get("email"),
        "empresa_id": payload.get("empresa_id"),
        "rol": payload.get("rol"),
    }
    access_token = create_access_token(token_data)

    return AccessTokenResponse(access_token=access_token)


@router.post("/logout")
async def logout(body: LogoutRequest, db: AsyncSession = Depends(get_db)):
    """Cerrar sesión invalidando el refresh token."""
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token == body.refresh_token)
    )
    rt = result.scalar_one_or_none()

    if rt:
        rt.revocado = True
        await db.commit()

    return {"message": "Sesión cerrada exitosamente"}


@router.get("/me", response_model=UserProfile)
async def me(current_user=Depends(get_current_active_user)):
    """Obtener perfil del usuario autenticado."""
    return UserProfile(
        id=current_user.id,
        email=current_user.email,
        nombre=current_user.nombre,
        apellido=current_user.apellido,
        empresa_id=current_user.empresa_id,
        empresa_nombre=current_user.empresa.nombre if current_user.empresa else None,
        rol=current_user.rol.nombre if current_user.rol else "operador",
        activo=current_user.activo,
        fecha_creacion=current_user.fecha_creacion,
    )
