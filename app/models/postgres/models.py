"""
Modelos SQLAlchemy para PostgreSQL.
Tablas: empresas, roles, usuarios, sensores, gateways,
        sensor_gateway_rel, alertas_config, refresh_tokens.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import relationship

from app.models.postgres.base import Base


def utcnow():
    return datetime.now(timezone.utc)


# ── Empresas ──────────────────────────────────────────────────────
class Empresa(Base):
    __tablename__ = "empresas"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre = Column(String(255), unique=True, nullable=False)
    direccion = Column(String(500), nullable=True)
    telefono = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    fecha_creacion = Column(DateTime(timezone=True), default=utcnow)
    activo = Column(Boolean, default=True)
    modulos_habilitados = Column(JSON, default=list)  # ej: ['subestacion']

    # Relaciones
    usuarios = relationship("Usuario", back_populates="empresa", lazy="selectin")
    sensores = relationship("Sensor", back_populates="empresa", lazy="selectin")
    gateways = relationship("Gateway", back_populates="empresa", lazy="selectin")
    alertas_config = relationship("AlertaConfig", back_populates="empresa", lazy="selectin")


# ── Roles ─────────────────────────────────────────────────────────
class Rol(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nombre = Column(String(50), unique=True, nullable=False)  # admin, operador, superadmin
    descripcion = Column(String(255), nullable=True)

    usuarios = relationship("Usuario", back_populates="rol", lazy="selectin")


# ── Usuarios ──────────────────────────────────────────────────────
class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    nombre = Column(String(100), nullable=False)
    apellido = Column(String(100), nullable=False)
    password_hash = Column(String(255), nullable=False)
    empresa_id = Column(UUID(as_uuid=True), ForeignKey("empresas.id"), nullable=False)
    rol_id = Column(Integer, ForeignKey("roles.id"), nullable=False)
    activo = Column(Boolean, default=True)
    fecha_creacion = Column(DateTime(timezone=True), default=utcnow)

    empresa = relationship("Empresa", back_populates="usuarios", lazy="selectin")
    rol = relationship("Rol", back_populates="usuarios", lazy="selectin")
    refresh_tokens = relationship("RefreshToken", back_populates="usuario", lazy="noload")


# ── Sensores ──────────────────────────────────────────────────────
SENSOR_TYPES = ("gps_fall", "gateway", "subestacion")


class Sensor(Base):
    __tablename__ = "sensores"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    devEui = Column(String(50), unique=True, nullable=False)
    nombre = Column(String(255), nullable=False)
    tipo = Column(
        Enum("gps_fall", "gateway", "subestacion", name="sensor_type_enum"),
        nullable=False,
    )
    empresa_id = Column(UUID(as_uuid=True), ForeignKey("empresas.id"), nullable=False)
    latitud = Column(Float, nullable=True)
    longitud = Column(Float, nullable=True)
    config = Column(JSON, default=dict)
    ultimo_keepalive = Column(DateTime(timezone=True), nullable=True)
    activo = Column(Boolean, default=True)
    fecha_creacion = Column(DateTime(timezone=True), default=utcnow)

    empresa = relationship("Empresa", back_populates="sensores", lazy="selectin")
    gateway_info = relationship("Gateway", back_populates="sensor", uselist=False, lazy="selectin")
    sensor_gateway_rels = relationship("SensorGatewayRel", back_populates="sensor", lazy="noload")

    __table_args__ = (
        Index("ix_sensores_empresa_id", "empresa_id"),
        Index("ix_sensores_devEui", "devEui"),
        Index("ix_sensores_tipo", "tipo"),
    )


# ── Gateways ──────────────────────────────────────────────────────
class Gateway(Base):
    __tablename__ = "gateways"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sensor_id = Column(UUID(as_uuid=True), ForeignKey("sensores.id"), unique=True, nullable=False)
    gateway_id_hex = Column(String(50), unique=True, nullable=False)  # gatewayId de rxInfo
    nombre = Column(String(255), nullable=False)
    latitud = Column(Float, nullable=True)
    longitud = Column(Float, nullable=True)
    empresa_id = Column(UUID(as_uuid=True), ForeignKey("empresas.id"), nullable=False)
    activo = Column(Boolean, default=True)
    ultimo_mensaje = Column(DateTime(timezone=True), nullable=True)

    sensor = relationship("Sensor", back_populates="gateway_info", lazy="selectin")
    empresa = relationship("Empresa", back_populates="gateways", lazy="selectin")
    sensor_gateway_rels = relationship("SensorGatewayRel", back_populates="gateway", lazy="noload")


# ── Relación Sensor-Gateway ──────────────────────────────────────
class SensorGatewayRel(Base):
    __tablename__ = "sensor_gateway_rel"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sensor_id = Column(UUID(as_uuid=True), ForeignKey("sensores.id"), nullable=False)
    gateway_id = Column(UUID(as_uuid=True), ForeignKey("gateways.id"), nullable=False)
    ultima_comunicacion = Column(DateTime(timezone=True), default=utcnow)

    sensor = relationship("Sensor", back_populates="sensor_gateway_rels")
    gateway = relationship("Gateway", back_populates="sensor_gateway_rels")

    __table_args__ = (
        Index("ix_sensor_gateway_rel_composite", "sensor_id", "gateway_id"),
        UniqueConstraint("sensor_id", "gateway_id", name="uq_sensor_gateway"),
    )


# ── Configuración de Alertas ─────────────────────────────────────
class AlertaConfig(Base):
    __tablename__ = "alertas_config"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id = Column(UUID(as_uuid=True), ForeignKey("empresas.id"), nullable=False)
    tipo_alerta = Column(
        Enum("movimiento", "critica", "desconexionGW", "subestacion", name="tipo_alerta_enum"),
        nullable=False,
    )
    habilitado = Column(Boolean, default=True)

    empresa = relationship("Empresa", back_populates="alertas_config")

    __table_args__ = (
        UniqueConstraint("empresa_id", "tipo_alerta", name="uq_empresa_tipo_alerta"),
    )


# ── Refresh Tokens ────────────────────────────────────────────────
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    token = Column(String(500), unique=True, nullable=False)
    expira = Column(DateTime(timezone=True), nullable=False)
    revocado = Column(Boolean, default=False)

    usuario = relationship("Usuario", back_populates="refresh_tokens")
