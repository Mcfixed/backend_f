"""
Script para crear un seed inicial de datos en la base de datos.
Ejecutar una vez después de la primera migración:
    python -m app.seed
"""

import asyncio
import sys
import os

# Agregar el directorio padre al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.database import AsyncSessionLocal, engine
from app.core.security import hash_password
from app.models.postgres.base import Base
from app.models.postgres.models import Empresa, Rol, Usuario


async def seed():
    """Insertar datos iniciales: roles, empresa demo, usuario admin."""

    # Crear tablas si no existen
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        # ── Roles ──────────────────────────────────────────────
        roles_data = [
            {"nombre": "superadmin", "descripcion": "Administrador global del sistema"},
            {"nombre": "admin", "descripcion": "Administrador de empresa"},
            {"nombre": "operador", "descripcion": "Operador de monitoreo"},
        ]

        from sqlalchemy import select

        for rd in roles_data:
            exists = await db.execute(select(Rol).where(Rol.nombre == rd["nombre"]))
            if not exists.scalar_one_or_none():
                db.add(Rol(**rd))

        await db.commit()

        # ── Empresa demo ───────────────────────────────────────
        demo_empresa = await db.execute(
            select(Empresa).where(Empresa.nombre == "Empresa Demo")
        )
        empresa = demo_empresa.scalar_one_or_none()
        if not empresa:
            empresa = Empresa(
                nombre="Empresa Demo",
                direccion="Dirección de ejemplo",
                email="demo@wisensor.com",
                modulos_habilitados=["subestacion"],
            )
            db.add(empresa)
            await db.commit()
            await db.refresh(empresa)

        # ── Usuario superadmin ─────────────────────────────────
        superadmin_role = await db.execute(
            select(Rol).where(Rol.nombre == "superadmin")
        )
        sa_role = superadmin_role.scalar_one_or_none()

        admin_exists = await db.execute(
            select(Usuario).where(Usuario.email == "admin@wisensor.com")
        )
        if not admin_exists.scalar_one_or_none():
            admin = Usuario(
                email="admin@wisensor.com",
                nombre="Admin",
                apellido="WiSensor",
                password_hash=hash_password("admin123"),
                empresa_id=empresa.id,
                rol_id=sa_role.id,
            )
            db.add(admin)
            await db.commit()
            print("✅ Usuario superadmin creado: admin@wisensor.com / admin123")

        # ── Usuario operador demo ──────────────────────────────
        op_role = await db.execute(select(Rol).where(Rol.nombre == "operador"))
        op_role = op_role.scalar_one_or_none()

        op_exists = await db.execute(
            select(Usuario).where(Usuario.email == "operador@wisensor.com")
        )
        if not op_exists.scalar_one_or_none():
            operador = Usuario(
                email="operador@wisensor.com",
                nombre="Operador",
                apellido="Demo",
                password_hash=hash_password("operador123"),
                empresa_id=empresa.id,
                rol_id=op_role.id,
            )
            db.add(operador)
            await db.commit()
            print("✅ Usuario operador creado: operador@wisensor.com / operador123")

        print("\n🌱 Seed completado exitosamente!")
        print(f"   Empresa: {empresa.nombre} (ID: {empresa.id})")


if __name__ == "__main__":
    asyncio.run(seed())
