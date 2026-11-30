# Resultados de carga de G13: escenarios A-D

Corridas del 30/11/2026 contra G13 en local, con el kit de [`devops/k6/load`](../README.md). Se
hicieron el mismo día en que G13 mergeó la emisión de ofertas (PR #26) y la consulta de la
solicitud (PR #27), que hasta el 29/11 impedían medir el flujo completo. Las pruebas son en local
por indicación de la cátedra.

## Entorno y procedimiento

- **App:** G13 en `main` `7511d6d`, imagen de Docker (uvicorn, un proceso, como el `Dockerfile`
  del grupo). MySQL 8.4, Redis 7, WireMock 3.13.2 como M1-M8 y otel-lgtm, todo en contenedores.
- **Generador:** k6 v2.4.0 nativo en Windows, contra `127.0.0.1`.
- **Máquina:** la misma notebook que en las corridas de G04: Intel i7-1255U (10 núcleos, 12
  hilos), 15,7 GB de RAM. Docker Desktop tiene 12 CPU y 7,6 GB.
- **Condiciones iguales a las de G04**, para que las dos implementaciones se puedan comparar:
  - perfil de ciclo cerrado: 1 minuto de subida, 5 sostenidos y 1 de bajada;
  - antes de cada corrida, datos de prueba nuevos, base y Redis vacíos y app reiniciada;
  - antes de cada escenario, la verificación previa de 1 VU que exige el kit para G13 (pasó en
    las cinco corridas: `preflight-summary.json`), y después base y Redis vacíos otra vez;
  - corte de cada pedido HTTP en 10 s;
  - pool de SQLAlchemy por defecto de G13 (5 conexiones + 10 extra);
  - una sola implementación a la vez: los contenedores de G04 se apagaron.

Para repetirlas: `bash devops/k6/load/local/preparar.sh` y después
`K6_BIN=... PRIVADO=... bash devops/k6/load/local/escenario.sh 50 g13-A-50vu` (los scripts son
los mismos que los de G04, adaptados a G13). Las tablas se arman con
`python devops/k6/load/local/resumir_corridas.py devops/k6/load/reportes/g13-*`.

Cambio en el kit: el adaptador de G13 ahora verifica la asignación con
`GET /api/v1/solicitudes/{id}` (estado `asignada` y conductor ganador), igual que en G04. Por eso
se habilitaron los perfiles de más de 5 VU.

## Rendimiento

| Escenario | Asignaciones verificadas | Pedidos por segundo | % errores HTTP | HTTP p50 / p95 / p99 (ms) | Hasta la oferta p50 / p95 (ms) | Dobles asignaciones |
|---|---|---|---|---|---|---|
| A · 50 VU | 113 de 1.808 (6,2 %) | 5,8 | 70,4 % | 9.999 / 10.000 / 10.001 | 297 / 2.787 | 0 |
| B · 100 VU | 29 de 3.618 (0,8 %) | 9,1 | 93,5 % | 9.999 / 10.000 / 10.001 | 500 / 7.943 | 0 |
| C · 500 VU | 0 de 18.228 (0 %) | 42,6 | 99,8 % | 9.999 / 10.000 / 10.001 | 3.779 / 8.001 | 0 |
| D · 1000 VU | 0 de 36.482 (0 %) | 84,9 | 99,96 % | 9.999 / 10.000 / 10.006 | 8.000 / 8.001 | 0 |
| A con el arreglo de la sesión (experimento) | 1.303 de 1.332 (97,8 %) | 17,5 | 0,4 % | 1.557 / 3.677 / 4.683 | 1.254 / 2.825 | 0 |

"Hasta la oferta" es el tiempo desde la creación de la solicitud hasta que la oferta se puede
consultar (meta de RNF-16: p95 por debajo de 2 s). Todos los errores de flujo son cortes de 10 s
(`timeout`).

## Recursos

CPU de los contenedores como en `docker stats`: 100 % equivale a un núcleo.

| Escenario | CPU app máx / prom | Memoria app máx | CPU MySQL máx | CPU WireMock máx | CPU de la máquina prom / máx | CPU de k6 máx |
|---|---|---|---|---|---|---|
| A · 50 VU | 740 % / 51 % | 207 MiB | 38 % | 90 % | 44 % / 92 % | 0,8 % |
| B · 100 VU | 420 % / 22 % | 310 MiB | 43 % | 102 % | 37 % / 94 % | 1,0 % |
| C · 500 VU | 549 % / 26 % | 1.075 MiB | 30 % | 142 % | 50 % / 78 % | 4,0 % |
| D · 1000 VU | 152 % / 46 % | 2.063 MiB | 28 % | 162 % | 57 % / 98 % | 7,9 % |
| A con el arreglo | 1.086 % / 504 % | 166 MiB | 43 % | 106 % | 79 % / 93 % | 0,8 % |

## Métricas del módulo (base al final de cada corrida)

| Escenario | Solicitudes en la base | Asignadas | Sin terminar (pendiente / buscando) | Ofertas aceptadas / vencidas | Tiempo hasta la asignación p50 / p95 |
|---|---|---|---|---|---|
| A · 50 VU | 179 | 115 | 31 / 33 | 115 / 38 | 6,0 / 9,6 s |
| B · 100 VU | 93 | 33 | 35 / 25 | 33 / 28 | s/d |
| C · 500 VU | 41 | 0 | 26 / 15 | 0 / 10 | sin asignaciones |
| D · 1000 VU | 40 | 0 | 31 / 9 | 0 / 0 | sin asignaciones |
| A con el arreglo | 1.332 | 1.303 | 0 / 29 | 1.303 / 58 | 8,9 / 14,3 s |

El tiempo hasta la asignación sale de `m5.solicitud.tiempo_asignacion` (Prometheus de otel-lgtm)
e incluye los 2 a 5 s que tarda el conductor simulado.

## Análisis

- **G13 colapsa desde 50 VU, pero no por falta de capacidad.** Con 50 VU solo el 6 % de los
  flujos termina, y con 500 y 1000 ninguno. Sin embargo, durante la corrida de 100 VU la app
  usaba el 1 % de CPU, MySQL y WireMock estaban casi sin uso y no había esperas de bloqueos en la
  base. En 7 minutos de A, la base registró solo 179 solicitudes, aunque k6 intentó 1.808 flujos.
- **Las conexiones a la base quedan retenidas.** La app registra cientos de
  `sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached` (499 en A, 544 en B,
  598 en C, 594 en D). Durante C, MySQL mostraba las 15 conexiones con la transacción abierta y
  sin consultas, y un volcado de los hilos de la app con py-spy (`g13-C-500vu/pyspy-hilos-app.txt`)
  muestra los 40 hilos de trabajo esperando una conexión y ninguno usando la base. Las trazas lo
  confirman: un `POST /api/v1/solicitudes` esperó 290 s en cola y después 30 s una conexión
  (el `pool_timeout` de SQLAlchemy) antes de fallar.
- **Causa:** `crear_solicitud` (`app/main.py:242`) recibe la sesión con `Depends(obtener_db)`.
  En FastAPI 0.143, una dependencia con `yield` se cierra por defecto *después* de enviar la
  respuesta, es decir, después de las tareas en segundo plano. Después del `commit`, el
  `db.refresh` y `procesar_evento` vuelven a tomar una conexión, que queda retenida mientras
  corre `ejecutar_busqueda`. Pero esa búsqueda abre su propia sesión y necesita una segunda
  conexión. Con 15 creaciones simultáneas, las 15 conexiones quedan esperando a su propia
  búsqueda y nada avanza hasta que vencen los 30 s del pool: unas 15 solicitudes cada 30 s.
- **Experimento que lo confirma:** en una copia descartable (no se subió a ningún repositorio) se
  cambió solo esa línea por `Depends(obtener_db, scope="function")`, que cierra la sesión antes de
  responder. Con 50 VU, las asignaciones verificadas pasan de 6,2 % a 97,8 %, los errores HTTP de
  70 % a 0,4 % y desaparecen los errores del pool. Con el arreglo, la CPU de la app pasa a ser el
  límite (504 % de promedio): es el siguiente cuello de botella.
- **RNF-16** (oferta en menos de 2 s, p95): no se cumple ni con 50 VU (2,8 s), tampoco con el
  arreglo.
- **RNF-08** (asignación única): 0 dobles asignaciones en todas las corridas.
- **El generador no limita:** k6 usó como máximo el 7,9 % de la CPU de la máquina.

## Comparación con G04 (mismas condiciones)

| Escenario | G04: asignaciones verificadas | G13: asignaciones verificadas | G13 con el arreglo |
|---|---|---|---|
| A · 50 VU | 100 % (2.265) | 6,2 % (113) | 97,8 % (1.303) |
| B · 100 VU | 100 % (2.403) | 0,8 % (29) | sin medir |
| C · 500 VU | 0,2 % (67) | 0 % | sin medir |
| D · 1000 VU | 0 % | 0 % | sin medir |

G04 sostiene 100 VU y colapsa con 500 por saturación real (un proceso de Node y 5 conexiones).
G13 colapsa ya con 50 por un error de manejo de sesiones que se corrige con una línea. Con el
arreglo, G13 con 50 VU completa 1.303 flujos (unos 3,1 por segundo) contra 2.265 de G04.

## Recomendaciones para G13

1. **Cerrar la sesión antes de responder en `crear_solicitud`:** `Depends(obtener_db,
   scope="function")` en `app/main.py:242`, o no volver a usar la sesión después del `commit`. Es
   el cambio que destraba todo lo demás (experimento de arriba).
2. **Varios procesos de uvicorn** (`--workers`) o varias instancias, con el pool en proporción:
   con el arreglo, la CPU de un solo proceso es el siguiente límite.
3. **Bajar el `pool_timeout`** (hoy 30 s) y responder 503 cuando no hay conexión: con 30 s, un
   pedido trabado retiene un hilo mucho más que lo que espera el cliente.
4. **No consultar el JWKS de M1 en cada pedido:** `validar_token` (`app/auth.py`) crea un
   `PyJWKClient` nuevo cada vez, aunque ya existe `_get_jwks_client` con caché.
