# Desarrollo de Software 2026 — TPI

## Grupo 13 — M5: Solicitud y Despacho

### Descripción del proyecto

Este repositorio corresponde al **Trabajo Práctico Integrador (TPI)** de la asignatura Desarrollo de Software — 2026.

El proyecto consiste en desarrollar una **plataforma distribuida de movilidad urbana bajo demanda**, que permita conectar clientes que solicitan viajes con conductores habilitados para prestar servicios de transporte en auto o moto.

Nuestro grupo tiene asignado el **Módulo M5 — Solicitud y Despacho**, responsable de gestionar solicitudes de viaje, buscar y reservar conductores disponibles, emitir ofertas con vencimiento, garantizar la asignación única por solicitud y mantener la trazabilidad completa del despacho.

### Integrantes — Grupo 13

1. Barberan, Facundo
2. Bassi, Ayelen
3. Escalante, Alejo
4. Franco, Ivan
5. Lopez, Agustin
6. Mendez, Joaquin
7. Quiroz, Ariel
8. Gomez Samardich, Agustin
9. Servin, Santiago

### Tecnologías utilizadas

| Tecnología | Propósito |
|---|---|
| Python 3.10 | Lenguaje de programación |
| FastAPI | Desarrollo de la API REST |
| SQLAlchemy | Acceso y persistencia de datos mediante ORM |
| MySQL 8.4 | Base de datos relacional principal |
| Redis 7 | Caché de ofertas, idempotencia y locks distribuidos de asignación |
| RabbitMQ 4 | Consumo asíncrono de eventos de cancelación de viaje desde M6 |
| Keycloak (OAuth2 / JWT) | Autenticación y autorización por roles (`CLIENTE`, `CONDUCTOR`, `SERVICIO`, `OPERADOR`) |
| OpenTelemetry | Instrumentación de trazas y métricas de negocio |
| Docker y Docker Compose | Ejecución de la API, base de datos, caché y broker en contenedores |
| OpenAPI 3.1 / Swagger | Documentación y pruebas interactivas de endpoints |
| pytest y HTTPX | Pruebas unitarias, de integración y concurrencia |
| Git y GitHub | Control de versiones y trabajo colaborativo |

### Requerimientos funcionales — M5

| ID | Requerimiento | Estado |
|---|---|---|
| RF-5.1 | Solicitud de viaje inmediato y estimación de tarifa | Implementado |
| RF-5.2 | Solicitud desde reserva | Implementado |
| RF-5.3 | Búsqueda y reserva temporal de candidatos | Implementado |
| RF-5.4 | Oferta con vencimiento | Implementado |
| RF-5.5 | Aceptar o rechazar ofertas | Implementado |
| RF-5.6 | Asignación única | Implementado |
| RF-5.7 | Cancelación previa | Implementado |
| RF-5.8 | Sin disponibilidad | Implementado |
| RF-5.9 | Trazabilidad del despacho | Implementado |

### Integración con otros módulos

El módulo M5 se comunica con los siguientes servicios del ecosistema:

- **M1 — Autenticación y Autorización (Keycloak):** validación de tokens JWT (`RS256` mediante JWKS) de clientes, conductores y servicios, y emisión de tokens de servicio (`client_credentials`) para llamadas entre módulos.
- **M2 — Clientes:** verificación del estado de cuenta (`ACTIVO` / `BLOQUEADO`) antes de registrar una solicitud inmediata.
- **M3 — Conductores y Vehículos:** envío de lotes de ofertas a conductores, recepción de respuestas (aceptación o rechazo) y consulta del vehículo activo del conductor ganador.
- **M4 — Ubicación y Disponibilidad:** consulta de distancia/duración para estimaciones, búsqueda de conductores cercanos y reserva/liberación temporal de candidatos.
- **M6 — Viajes y Ciclo de Vida:** creación del viaje tras confirmar la asignación (`POST /api/v1/trips`) y consumo de eventos `TripCancelled` desde RabbitMQ (`m6.events` -> `m5.trips`) para auditoría y redespacho.
- **M7 — Tarifas:** cálculo del importe orientativo previo a la confirmación del viaje.
- **M8 — Notificaciones:** envío asíncrono de hitos (`VIAJE_SOLICITADO`, `VIAJE_ASIGNADO`, `SOLICITUD_CANCELADA`, `BUSQUEDA_SIN_CONDUCTOR`).
- **M9 — Reservas de Viajes:** recepción e idempotencia de solicitudes activadas desde reservas programadas.

### Estructura del proyecto

```text
app/
  cache/
    redis_client.py
  models/
    despacho.py
    evento_m6.py
    evento_notificacion.py
    oferta.py
    solicitud.py
    trazabilidad.py
  observability/
    metricas.py
  routers/
    busqueda.py
    oferta.py
    trazabilidad.py
    routers_oferta.py
  schemas/
    busqueda.py
    oferta.py
    schema_oferta.py
    trazabilidad.py
  services/
    asignacion.py
    busqueda.py
    clientes.py
    clientes_m3.py
    clientes_m4.py
    clientes_m6.py
    consumidor_m6.py
    despacho.py
    estimacion.py
    eventos_m6.py
    notificaciones.py
    ofertas_service.py
    sin_disponibilidad.py
    trazabilidad.py
  auth.py
  database.py
  main.py
Contratos/
  openapi.yml
tests/
  conftest.py
  test_main.py
  test_consulta_solicitud.py
  test_integracion_m6.py
  test_m4_reserva.py
  test_rf_5_1.py
  test_rf_5_2_reserva.py
  test_rf_5_3.py
  test_rf_5_5.py
  test_rf_5_6_asignacion.py
  test_rf_5_8_sin_disponibilidad.py
  test_rf_5_9_trazabilidad.py
  test_seguridad_cache.py
trabajo-de-investigacion-/
  Grupo 13 Trabajo de Investigacion.pdf
.env.example
compose.yaml
crear_tablas.py
Dockerfile
pytest.ini
README.md
requirements.txt
```

### Ejecución del proyecto

Para ejecutar el proyecto es necesario tener instalados **Docker y Docker Compose**.

1. Clonar el repositorio y acceder a su carpeta.
2. Crear un archivo `.env` a partir de `.env.example`, completando las credenciales de MySQL, RabbitMQ (`RABBITMQ_USER`, `RABBITMQ_PASSWORD`, `RABBITMQ_URL`), Keycloak (`KEYCLOAK_*`) y las URLs de los módulos externos.
3. Construir e iniciar los servicios:

```bash
docker compose up -d --build
```

4. Crear las tablas de la base de datos, si todavía no existen:

```bash
docker compose exec api python crear_tablas.py
```

5. Acceder a la documentación interactiva y endpoints de salud:

- Swagger UI: `http://localhost:8000/docs`
- Liveness check: `GET http://localhost:8000/health`
- Readiness check (MySQL + Redis): `GET http://localhost:8000/health/ready`

La API utiliza el puerto `8000`, MySQL se expone en el puerto `3307`, Redis en `6379` y RabbitMQ en `5672` (panel de gestión en `15672`).

### Endpoints implementados (`/api/v1`)

| Método | Ruta | Descripción | Acceso / Rol |
|---|---|---|---|
| `GET` | `/` | Devuelve un mensaje de estado del módulo M5 | Público |
| `POST` | `/api/v1/solicitudes/estimacion` | Consulta distancia, duración y tarifa estimada (RF-5.1) | `CLIENTE` |
| `POST` | `/api/v1/solicitudes` | Registra una solicitud de viaje inmediato con `Idempotency-Key` (RF-5.1) | `CLIENTE` |
| `POST` | `/api/v1/solicitudes/desde-reserva` | Activa una reserva proveniente de M9 de forma idempotente (RF-5.2) | `SERVICIO` |
| `POST` | `/api/v1/solicitudes/{solicitud_id}/busqueda` | Inicia la búsqueda y reserva temporal de candidatos en M4 (RF-5.3) | Titular / `SERVICIO` / `OPERADOR` |
| `GET` | `/api/v1/solicitudes/{solicitud_id}/ofertas` | Lista las ofertas emitidas para una solicitud (RF-5.4) | Titular / `SERVICIO` / `OPERADOR` |
| `GET` | `/api/v1/conductores/{conductor_id}/ofertas` | Lista las ofertas recibidas por un conductor (RF-5.4) | Conductor / `SERVICIO` / `OPERADOR` |
| `POST` | `/api/v1/ofertas/` | Crea una oferta individual con tiempo de vencimiento (RF-5.4) | Autenticado |
| `POST` | `/api/v1/ofertas/{oferta_id}/responder` | Registra aceptación o rechazo enviado por M3 (RF-5.5 / RF-5.6) | `SERVICIO` |
| `GET` | `/api/v1/solicitudes/{solicitud_id}` | Consulta el estado actual de una solicitud (RF-5.6 / RF-5.8) | Titular / `SERVICIO` / `OPERADOR` |
| `POST` | `/api/v1/solicitudes/{solicitud_id}/cancelar` | Cancela una solicitud antes de la asignación (RF-5.7) | `CLIENTE` (titular) |
| `GET` | `/api/v1/solicitudes/{solicitud_id}/historial` | Devuelve la trazabilidad cronológica del despacho (RF-5.9) | Titular / `SERVICIO` / `OPERADOR` |

### Persistencia, concurrencia y procesos en segundo plano

- **Persistencia (MySQL):** almacena solicitudes (`pendiente`, `buscando`, `asignada`, `cancelada`, `sin_disponibilidad`), ofertas (`pendiente`, `aceptada`, `rechazada`, `vencida`, `cancelada`), historial de cambios de estado, eventos de trazabilidad (`EventoDespacho`), eventos de M6 procesados (`EventoM6`) y cola persistente de notificaciones (`EventoNotificacion`).
- **Asignación única (RF-5.6):** combina locks distribuidos en **Redis** y actualizaciones condicionales atómicas en **MySQL** para garantizar que ante respuestas simultáneas de múltiples conductores solo una aceptación gane la solicitud, cancelando las restantes y liberando las reservas en M4.
- **Tareas en segundo plano y mensajería:**
  - *Revisión sin disponibilidad (RF-5.8):* vence ofertas expiradas, ejecuta nuevas rondas de búsqueda y cierra solicitudes agotadas como `sin_disponibilidad` notificando `BUSQUEDA_SIN_CONDUCTOR` a M8.
  - *Reintentos de integración:* reenvía notificaciones pendientes a M8 y reintenta la creación de viajes en M6 ante fallos temporales.
  - *Consumidor RabbitMQ (`M6 -> M5`):* procesa de forma idempotente (por `eventId`) los eventos `TripCancelled` en la cola `m5.trips` y dispara redespacho automático cuando `requiresRedispatch` es verdadero.

### Pruebas automatizadas

El proyecto utiliza **pytest** para ejecutar pruebas unitarias, de integración, seguridad JWT y concurrencia.

Para ejecutar toda la suite dentro del contenedor de Docker:

```bash
docker compose exec api pytest -v
```

### Contrato OpenAPI

El contrato OpenAPI (`v1.5.3`) con todos los endpoints, esquemas de datos, respuestas de error (`application/problem+json`) e integraciones entre módulos se encuentra en:

`Contratos/openapi.yml`

### Estado del proyecto

**Implementación funcional completa — Segunda entrega (TP2).**

Durante el TP2 se completaron e integraron los siguientes componentes:

- **Requerimientos funcionales completos (RF-5.1 a RF-5.9):** estimación de tarifa, alta idempotente de solicitudes inmediatas y desde reserva, búsqueda y bloqueo temporal de conductores, ofertas con vencimiento, resolución de respuestas (`409` / `410` Problem Details), asignación única concurrente, cancelación previa, cierre por falta de disponibilidad y auditoría cronológica del despacho.
- **Seguridad con Keycloak (M1):** validación de firmas JWT (`RS256` vía JWKS con caché), control de acceso basado en roles y obtención/caché de tokens de servicio (`client_credentials`) para la comunicación entre microservicios.
- **Integración síncrona y asíncrona entre módulos:** comunicación HTTP con M2, M3, M4, M6, M7 y M8, más consumo asíncrono de eventos `TripCancelled` desde M6 mediante **RabbitMQ** con deduplicación por `eventId` y redespacho.
- **Caché y observabilidad:** integración de **Redis** para locks distribuidos e invalidación de ofertas, endpoints de salud (`/health`, `/health/ready`) y métricas/trazas con **OpenTelemetry**.
- **Suite de pruebas automatizadas:** cobertura integral con `pytest` (unitarias, integración, seguridad y concurrencia) validada tanto en local como en CI/CD.

---

**Asignatura:** Desarrollo de Software  
**Año:** 2026  
**Grupo:** 13  
**Módulo asignado:** M5 — Solicitud y Despacho