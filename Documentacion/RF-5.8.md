# RF-5.8 — Sin disponibilidad

> El sistema deberá informar cuando no existan candidatos adecuados o finalice el período de búsqueda.

## Alcance

La búsqueda inicial (RF-5.3) ya cierra una solicitud como `sin_disponibilidad` cuando no consigue candidatos. El RF-5.8 cubre lo que pasa después y avisa el resultado.

La lógica está en `app/services/sin_disponibilidad.py`. Una tarea automática revisa cada pocos segundos las solicitudes en `buscando`.

## Reglas, en orden

1. Las ofertas con el plazo cumplido pasan a `vencida`, aunque nadie las consulte.
2. Si terminó el plazo total de búsqueda, se cierra (`plazo_vencido`).
3. Si quedan ofertas pendientes, se espera.
4. Si no quedan intentos, se cierra (`intentos_agotados`).
5. En otro caso se hace un nuevo intento, sin volver a ofertar a quien ya recibió una oferta. Si no hay conductores nuevos o no se puede reservar ninguno, se cierra (`sin_candidatos`).

Un error de M3 o M4 no equivale a "no hay conductores": se reintenta. Si el último intento no llegó a crear ofertas, se espera un margen antes del siguiente, para no duplicar una búsqueda en curso.

## Qué pasa al cerrar

- La solicitud pasa de `buscando` a `sin_disponibilidad`. El cambio es condicional: no pisa una asignación ni una cancelación.
- Las ofertas que sigan pendientes pasan a `cancelada`.
- Se registran el historial, la trazabilidad (evento `busqueda`, `resultado: agotada` y el motivo) y la métrica.
- Se liberan en M4 los conductores que recibieron ofertas.
- Se envía a M8 `BUSQUEDA_SIN_CONDUCTOR`, una sola vez por solicitud. Si falla, lo reintenta la tarea de notificaciones existente. También se avisan los cierres hechos por el RF-5.3 (de la última hora).

M9 puede conocer el resultado con `GET /api/v1/solicitudes/{solicitud_id}`. No se agregaron endpoints.

## Configuración

Los valores por defecto son una propuesta del RF-5.8: no encontramos el plazo ni la cantidad de intentos definidos en la consigna ni en el contrato.

| Variable | Por defecto | Significado |
|---|---|---|
| `BUSQUEDA_PLAZO_SEG` | 120 | Duración máxima de la búsqueda, desde que empieza. |
| `BUSQUEDA_MAX_INTENTOS` | 3 | Intentos de búsqueda, contando el inicial. |
| `BUSQUEDA_ESPERA_REINTENTO_SEG` | 30 | Margen antes de reintentar un intento sin ofertas. |
| `BUSQUEDA_REVISION_SEG` | 5 | Cada cuánto se revisan las búsquedas. |

El plazo se controla en cada revisión, así que el cierre puede demorarse unos segundos.

El contador de intentos se guarda en MySQL (eventos de trazabilidad), sin columnas nuevas. La guía de Redis proponía una clave efímera, pero la aplicación sigue funcionando si Redis se cae y la cuenta se perdería.

## Pruebas

`tests/test_rf_5_8_sin_disponibilidad.py`, con M3, M4 y M8 simulados:

```bash
python -m pytest tests/test_rf_5_8_sin_disponibilidad.py -v
```

## Pendientes de coordinar con otros requerimientos

- **Liberación en M4 (RF-5.5, 5.6 y 5.7):** el contrato v1.5.3 pide liberar a cada conductor cuando rechaza o se le vence la oferta, y a todos al asignar o cancelar. El RF-5.8 libera solamente cuando cierra la búsqueda sin disponibilidad.
- **Reservas (RF-5.2 y 5.3):** `POST /solicitudes/desde-reserva` no inicia la búsqueda. Mientras la solicitud siga `pendiente`, el RF-5.8 no la revisa.
- **M8:** su contrato en el repositorio general no lista `BUSQUEDA_SIN_CONDUCTOR`; el contrato de M5 v1.5.3 indica que M8 lo acepta. Falta confirmarlo.
- **Redis caído:** en una prueba en Windows, cada llamada tardó unos 29 segundos. Ese tiempo puede hacer que un lote venza antes de llegar a M3.
