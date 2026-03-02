"""
Socket.IO Connection Manager.
Gestiona conexiones por empresa, broadcast de eventos y historial.
"""

import logging
from typing import Any, Dict, List, Optional
from uuid import UUID

import socketio

from app.core.config import settings
from app.core.security import decode_token

logger = logging.getLogger(__name__)

# Crear instancia async de Socket.IO
sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=settings.CORS_ORIGINS,
    logger=settings.DEBUG,
    engineio_logger=settings.DEBUG,
)

# App ASGI de Socket.IO (se monta en main.py)
sio_app = socketio.ASGIApp(sio, socketio_path="/socket.io")


class ConnectionManager:
    """Gestiona conexiones Socket.IO agrupadas por empresa."""

    def __init__(self):
        # {empresa_id: {sid: user_info}}
        self._connections: Dict[str, Dict[str, Dict[str, Any]]] = {}
        # Historial de últimos eventos por empresa (circular buffer)
        self._event_history: Dict[str, List[Dict[str, Any]]] = {}
        self._max_history = 50

    def add_connection(self, sid: str, empresa_id: str, user_info: dict) -> None:
        """Registra una nueva conexión en la sala de la empresa."""
        if empresa_id not in self._connections:
            self._connections[empresa_id] = {}
        self._connections[empresa_id][sid] = user_info
        logger.info(f"Conexión añadida: sid={sid}, empresa={empresa_id}")

    def remove_connection(self, sid: str) -> Optional[str]:
        """Elimina una conexión y retorna el empresa_id."""
        for empresa_id, sessions in self._connections.items():
            if sid in sessions:
                del sessions[sid]
                if not sessions:
                    del self._connections[empresa_id]
                logger.info(f"Conexión eliminada: sid={sid}, empresa={empresa_id}")
                return empresa_id
        return None

    def get_empresa_sids(self, empresa_id: str) -> List[str]:
        """Obtiene todos los SIDs conectados de una empresa."""
        return list(self._connections.get(empresa_id, {}).keys())

    def get_connection_count(self, empresa_id: str) -> int:
        return len(self._connections.get(empresa_id, {}))

    def add_to_history(self, empresa_id: str, event: dict) -> None:
        """Añade evento al historial circular de la empresa."""
        if empresa_id not in self._event_history:
            self._event_history[empresa_id] = []
        history = self._event_history[empresa_id]
        history.append(event)
        if len(history) > self._max_history:
            self._event_history[empresa_id] = history[-self._max_history:]

    def get_history(self, empresa_id: str) -> List[Dict[str, Any]]:
        """Retorna el historial de eventos de la empresa."""
        return self._event_history.get(empresa_id, [])


# Instancia global del manager
manager = ConnectionManager()


# ── Eventos Socket.IO ──────────────────────────────────────────────

@sio.event
async def connect(sid, environ, auth):
    """Autenticación al conectar: requiere token JWT."""
    token = None

    # Token puede venir en auth dict o en query params
    if auth and isinstance(auth, dict):
        token = auth.get("token")

    if not token:
        # Intentar extraer de query string
        query = environ.get("QUERY_STRING", "")
        params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        token = params.get("token")

    if not token:
        logger.warning(f"Conexión rechazada (sin token): sid={sid}")
        raise socketio.exceptions.ConnectionRefusedError("Token requerido")

    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise socketio.exceptions.ConnectionRefusedError("Token de acceso requerido")

        user_id = payload.get("sub")
        empresa_id = payload.get("empresa_id")

        if not user_id or not empresa_id:
            raise socketio.exceptions.ConnectionRefusedError("Token incompleto")

        user_info = {
            "user_id": user_id,
            "empresa_id": empresa_id,
        }

        # Registrar conexión y unir a la sala de la empresa
        manager.add_connection(sid, empresa_id, user_info)
        await sio.enter_room(sid, f"empresa_{empresa_id}")

        # Enviar historial de eventos recientes
        history = manager.get_history(empresa_id)
        if history:
            await sio.emit("historial", history, to=sid)

        logger.info(f"Cliente conectado: sid={sid}, user={user_id}, empresa={empresa_id}")

    except Exception as e:
        logger.error(f"Error en autenticación Socket.IO: {e}")
        raise socketio.exceptions.ConnectionRefusedError(str(e))


@sio.event
async def disconnect(sid):
    """Desconexión de un cliente."""
    empresa_id = manager.remove_connection(sid)
    if empresa_id:
        await sio.leave_room(sid, f"empresa_{empresa_id}")


@sio.event
async def subscribe(sid, data):
    """
    Suscripción a eventos específicos.
    data: {"sensor_id": "...", "alerta_id": "..."}
    """
    if isinstance(data, dict):
        sensor_id = data.get("sensor_id")
        alerta_id = data.get("alerta_id")
        if sensor_id:
            await sio.enter_room(sid, f"sensor_{sensor_id}")
        if alerta_id:
            await sio.enter_room(sid, f"alerta_{alerta_id}")


@sio.event
async def unsubscribe(sid, data):
    """Desuscripción de eventos específicos."""
    if isinstance(data, dict):
        sensor_id = data.get("sensor_id")
        alerta_id = data.get("alerta_id")
        if sensor_id:
            await sio.leave_room(sid, f"sensor_{sensor_id}")
        if alerta_id:
            await sio.leave_room(sid, f"alerta_{alerta_id}")


# ── Funciones de emisión (usadas desde los services) ──────────────

async def emit_alerta_nueva(empresa_id: str, alerta: dict) -> None:
    """Emitir nueva alerta a todos los clientes de la empresa."""
    event_data = {"type": "alerta_nueva", "data": alerta}
    manager.add_to_history(empresa_id, event_data)
    await sio.emit("alerta_nueva", alerta, room=f"empresa_{empresa_id}")


async def emit_punto_track_nuevo(empresa_id: str, alerta_id: str, punto: dict) -> None:
    """Emitir nuevo punto de seguimiento."""
    event_data = {"type": "punto_track_nuevo", "data": punto}
    manager.add_to_history(empresa_id, event_data)
    await sio.emit("punto_track_nuevo", punto, room=f"empresa_{empresa_id}")
    await sio.emit("punto_track_nuevo", punto, room=f"alerta_{alerta_id}")


async def emit_sensor_actualizado(empresa_id: str, sensor_data: dict) -> None:
    """Emitir actualización de sensor."""
    event_data = {"type": "sensor_actualizado", "data": sensor_data}
    manager.add_to_history(empresa_id, event_data)
    await sio.emit("sensor_actualizado", sensor_data, room=f"empresa_{empresa_id}")
    sensor_id = sensor_data.get("sensor_id")
    if sensor_id:
        await sio.emit("sensor_actualizado", sensor_data, room=f"sensor_{sensor_id}")


async def emit_desconexion_gateway(empresa_id: str, gateway_data: dict) -> None:
    """Emitir desconexión de gateway."""
    event_data = {"type": "desconexion_gateway", "data": gateway_data}
    manager.add_to_history(empresa_id, event_data)
    await sio.emit("desconexion_gateway", gateway_data, room=f"empresa_{empresa_id}")
