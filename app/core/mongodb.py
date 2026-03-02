"""
Conexión asíncrona a MongoDB con Motor.
Incluye creación de índices al iniciar.
"""

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from app.core.config import settings

_client: AsyncIOMotorClient | None = None
_db: AsyncIOMotorDatabase | None = None


async def connect_mongodb() -> None:
    """Conectar a MongoDB y crear índices."""
    global _client, _db
    _client = AsyncIOMotorClient(settings.MONGODB_URL)
    _db = _client[settings.MONGODB_DB_NAME]
    await _create_indexes()


async def close_mongodb() -> None:
    """Cerrar la conexión a MongoDB."""
    global _client
    if _client:
        _client.close()


def get_mongodb() -> AsyncIOMotorDatabase:
    """Obtener instancia de la base de datos MongoDB."""
    if _db is None:
        raise RuntimeError("MongoDB no está conectado. Llama a connect_mongodb() primero.")
    return _db


async def _create_indexes() -> None:
    """Crear índices necesarios en las colecciones de MongoDB."""
    db = get_mongodb()

    # raw_packets
    raw = db["raw_packets"]
    await raw.create_index("devEui")
    await raw.create_index("time")
    await raw.create_index("processed")
    await raw.create_index("empresa_id")
    await raw.create_index([("devEui", 1), ("time", -1)])

    # alerts
    alerts = db["alerts"]
    await alerts.create_index("devEui")
    await alerts.create_index("timestamp")
    await alerts.create_index("tipo")
    await alerts.create_index("empresa_id")
    await alerts.create_index("resuelta")
    await alerts.create_index([("empresa_id", 1), ("timestamp", -1)])
    await alerts.create_index([("devEui", 1), ("tipo", 1), ("resuelta", 1)])

    # alert_tracks
    tracks = db["alert_tracks"]
    await tracks.create_index("alerta_id")
    await tracks.create_index([("alerta_id", 1), ("timestamp", -1)])
