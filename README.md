# WiSensor LoRaWAN Monitor - Backend

Backend en **FastAPI** para el sistema de monitoreo de sensores LoRaWAN. Incluye API REST, Socket.IO para tiempo real, autenticación JWT, y soporte para PostgreSQL y MongoDB.

---

## 🚀 Inicio Rápido

### 1. Requisitos previos

- **Python 3.11+**
- **PostgreSQL 15+**
- **MongoDB 6+**

### 2. Configuración del entorno

```bash
# Clonar / acceder al directorio
cd backend

# Crear entorno virtual
python -m venv venv

# Activar entorno virtual
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt
```

### 3. Variables de entorno

```bash
# Copiar el archivo de ejemplo
copy .env.example .env   # Windows
cp .env.example .env     # Linux/Mac

# Editar .env con tus credenciales de PostgreSQL y MongoDB
```

### 4. Base de datos

```bash
# Crear la base de datos PostgreSQL
# (ejecutar en psql o pgAdmin)
CREATE DATABASE wisensor_db;

# Ejecutar migraciones
alembic upgrade head

# Cargar datos iniciales (roles, empresa demo, usuarios)
python -m app.seed
```

### 5. Ejecutar el servidor

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

La API estará disponible en:  
- **Swagger UI**: http://localhost:8000/docs  
- **ReDoc**: http://localhost:8000/redoc  
- **Health check**: http://localhost:8000/health

---

## 📋 Arquitectura

```
backend/
├── app/
│   ├── api/
│   │   ├── endpoints/       # Todos los endpoints REST
│   │   │   ├── auth.py      # Login, refresh, logout, me
│   │   │   ├── users.py     # CRUD usuarios
│   │   │   ├── empresas.py  # CRUD empresas
│   │   │   ├── sensores.py  # CRUD sensores + estadísticas
│   │   │   ├── gateways.py  # Gateways + analytics
│   │   │   ├── alertas.py   # Alertas + resolver
│   │   │   ├── dashboard.py # Mapa de calor, roles
│   │   │   └── webhook.py   # Webhook Node-RED
│   │   └── websocket/
│   │       └── manager.py   # Socket.IO server
│   ├── core/
│   │   ├── config.py        # Settings (Pydantic)
│   │   ├── database.py      # PostgreSQL async
│   │   ├── mongodb.py       # Motor async
│   │   └── security.py      # JWT, bcrypt, auth deps
│   ├── models/
│   │   ├── postgres/
│   │   │   ├── base.py      # DeclarativeBase
│   │   │   └── models.py    # Todas las tablas
│   │   └── mongo/
│   │       └── schemas.py   # Pydantic para MongoDB
│   ├── schemas/              # Request/Response Pydantic
│   ├── services/
│   │   ├── alertas.py       # CRUD alertas MongoDB
│   │   ├── gateways.py      # Gestión de gateways
│   │   └── procesamiento_mensaje.py  # Lógica del webhook
│   ├── main.py              # Punto de entrada FastAPI
│   └── seed.py              # Datos iniciales
├── alembic/                  # Migraciones
├── requirements.txt
├── alembic.ini
└── .env.example
```

---

## 🔐 Autenticación

El sistema usa **JWT** con access tokens (30 min) y refresh tokens (7 días).

### Usuarios de prueba (después del seed)

| Email | Contraseña | Rol |
|-------|-----------|-----|
| `admin@wisensor.com` | `admin123` | superadmin |
| `operador@wisensor.com` | `operador123` | operador |

### Ejemplo de login

```bash
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@wisensor.com", "password": "admin123"}'
```

**Respuesta:**
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer"
}
```

---

## 📡 Webhook (Node-RED)

Enviar datos de sensores al backend:

```bash
curl -X POST http://localhost:8000/webhook/node-red \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: tu_clave_secreta_node_red" \
  -d '{
    "time": "2025-01-15T10:30:00Z",
    "deviceInfo": {
      "devEui": "a1b2c3d4e5f60001",
      "deviceName": "Sensor GPS 001"
    },
    "object": {
      "freeFallFlag": false,
      "motionFlag": true,
      "latitude": -33.4489,
      "longitude": -70.6693,
      "battery": 3,
      "keepAlive": 0
    },
    "rxInfo": [
      {
        "gatewayId": "gw001abc",
        "rssi": -85,
        "snr": 7.5
      }
    ]
  }'
```

---

## 🔌 Socket.IO (Tiempo Real)

Conectar desde el frontend:

```javascript
import { io } from "socket.io-client";

const socket = io("http://localhost:8000", {
  path: "/ws/socket.io",
  auth: { token: "tu_access_token_jwt" }
});

// Eventos disponibles
socket.on("alerta_nueva", (data) => { /* nueva alerta */ });
socket.on("punto_track_nuevo", (data) => { /* nuevo punto de tracking */ });
socket.on("sensor_actualizado", (data) => { /* sensor actualizado */ });
socket.on("desconexion_gateway", (data) => { /* gateway desconectado */ });
socket.on("historial", (data) => { /* historial al reconectar */ });

// Suscribirse a un sensor específico
socket.emit("subscribe", { sensor_id: "uuid..." });
```

---

## 📊 Endpoints principales

| Método | Ruta | Descripción |
|--------|------|-------------|
| POST | `/auth/login` | Iniciar sesión |
| POST | `/auth/refresh` | Renovar access token |
| GET | `/auth/me` | Perfil del usuario |
| GET/POST | `/users` | Listar/crear usuarios |
| GET/POST | `/empresas` | Listar/crear empresas |
| GET/POST | `/sensores` | Listar/crear sensores |
| GET | `/sensores/{id}/estadisticas` | Series temporales RSSI/SNR/batería |
| GET | `/sensores/{id}/historial` | Mensajes crudos del sensor |
| GET | `/sensores/{id}/track/{alerta_id}` | Puntos de seguimiento |
| GET | `/gateways` | Listar gateways |
| GET | `/gateways/{id}/estadisticas` | Stats del gateway |
| GET | `/alertas` | Listar alertas |
| PUT | `/alertas/{id}/resolver` | Resolver alerta |
| GET | `/alertas/criticas/activas` | Alertas críticas en mapa |
| GET | `/alertas/ultimas` | Últimas alertas por tipo |
| GET | `/dashboard/mapa-calor` | Datos para heatmap |
| GET | `/dashboard/roles` | Roles disponibles |
| POST | `/webhook/node-red` | Recibir datos de sensores |

---

## 📦 Bases de datos

### PostgreSQL (relacional)
- `empresas`: Organizaciones
- `roles`: admin, operador, superadmin
- `usuarios`: Con aislamiento por empresa
- `sensores`: GPS/Fall, Gateway, Subestación
- `gateways`: Info específica de gateways
- `sensor_gateway_rel`: Relación sensor↔gateway
- `alertas_config`: Config de alertas por empresa
- `refresh_tokens`: Tokens de refresco

### MongoDB (eventos)
- `raw_packets`: Mensajes crudos de Node-RED
- `alerts`: Alertas generadas
- `alert_tracks`: Puntos de seguimiento GPS
- `sensor_estados`: Estados de subestaciones
- `dispositivos_desconocidos`: DevEuis no registrados
