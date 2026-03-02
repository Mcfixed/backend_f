"""
Punto de entrada principal de la aplicación FastAPI.
Configuración de lifespan, CORS, rate limiting, routers y Socket.IO.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import settings
from app.core.mongodb import close_mongodb, connect_mongodb

# Importar routers
from app.api.endpoints.auth import router as auth_router
from app.api.endpoints.users import router as users_router
from app.api.endpoints.empresas import router as empresas_router
from app.api.endpoints.sensores import router as sensores_router
from app.api.endpoints.gateways import router as gateways_router
from app.api.endpoints.alertas import router as alertas_router
from app.api.endpoints.dashboard import router as dashboard_router
from app.api.endpoints.webhook import router as webhook_router

# Socket.IO
from app.api.websocket.manager import sio_app, sio

# Gateway disconnect checker
from app.services.gateways import detectar_gateways_desconectados
from app.core.database import AsyncSessionLocal

# ── Logging ────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ── Background task: gateway disconnect checker ────────────────────
async def _gateway_checker_loop():
    """Ejecuta cada minuto la verificación de gateways desconectados."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                alertas = await detectar_gateways_desconectados(db)
                if alertas:
                    from app.api.websocket.manager import emit_desconexion_gateway
                    for alerta in alertas:
                        await emit_desconexion_gateway(
                            alerta.get("empresa_id", ""),
                            alerta,
                        )
        except Exception as e:
            logger.error(f"Error en gateway checker: {e}")
        await asyncio.sleep(60)  # cada 1 minuto


# ── Lifespan ───────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup y shutdown de la aplicación."""
    logger.info(f"Iniciando {settings.APP_NAME} v{settings.APP_VERSION}")

    # Conectar MongoDB
    await connect_mongodb()
    logger.info("MongoDB conectado")

    # Iniciar gateway checker
    checker_task = asyncio.create_task(_gateway_checker_loop())
    logger.info("Gateway checker iniciado")

    yield

    # Shutdown
    checker_task.cancel()
    try:
        await checker_task
    except asyncio.CancelledError:
        pass

    await close_mongodb()
    logger.info("MongoDB desconectado")
    logger.info("Aplicación finalizada")


# ── Rate Limiter ───────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

# ── Crear aplicación FastAPI ───────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="API para monitoreo de sensores LoRaWAN",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS ───────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Registrar routers ─────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(empresas_router)
app.include_router(sensores_router)
app.include_router(gateways_router)
app.include_router(alertas_router)
app.include_router(dashboard_router)
app.include_router(webhook_router)

# ── Montar Socket.IO ──────────────────────────────────────────────
app.mount("/ws", sio_app)

# ── Health check ───────────────────────────────────────────────────
@app.get("/health", tags=["Sistema"])
async def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


# ── Manejador global de excepciones ───────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Error no manejado: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Error interno del servidor"},
    )
