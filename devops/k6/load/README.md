# Verificar la asignación real en M5 (G13)

> **Actualización del 30/11/2026:** G13 mergeó la emisión de ofertas (PR #26) y
> `GET /api/v1/solicitudes/{id}` (PR #27). El adaptador ahora verifica la asignación guardada con
> esa consulta y los perfiles de 50, 100, 500 y 1000 VU están habilitados. Los resultados de los
> escenarios A-D están en [`reportes/README.md`](reportes/README.md) y el procedimiento, en
> [`local/`](local/). Lo que sigue describe el estado del 29/11, cuando el bloqueo seguía vigente.

Use la prueba básica estricta (`smoke`) de un usuario virtual (VU) para diagnosticar el flujo. No publique mediciones que solo comprueban la creación como si fueran asignaciones exitosas. El ejecutor usa las rutas registradas y no considera que la respuesta de la aceptación o la evidencia de las ofertas verifiquen la asignación de la solicitud. Los archivos del ejecutor, las métricas, la configuración y la preparación de datos de prueba son idénticos byte por byte a los de G04; el adaptador es específico de G13. La prueba E2E existente no cambia.

**Resultado local del 29 de noviembre de 2026 (UTC):** en G13 se corrigieron los datos de prueba para que la consulta coincidiera con la regla de M4. En la primera serie, esa consulta devolvió `404`; en las dos corridas posteriores con 1 VU, devolvió `200`, pero no se generaron ofertas. No se ejecutó la aceptación, la verificación final ni la prueba con 5 VU. Causa identificada después en el código: en `main` nadie llama a `emitir_lote_ofertas` (`app/services/ofertas_service.py`) después de la búsqueda, así que no se crean ofertas. Consulte la [bitácora](../../bitacora.md#29112026---pruebas-básicas-de-carga-contra-m5-local) para ver las referencias a la evidencia externa.

**Alcance:** se realizaron verificaciones sintéticas de contrato y pruebas básicas contra M5 en un entorno local aislado, sin escenarios de alta carga. La infraestructura, el despliegue y la validación en la nube exigida por el punto 5 de la consigna (página 7) quedan fuera del alcance de este trabajo.

Para reproducir las verificaciones sintéticas sin M5 ni WireMock, ejecute `K6_BIN=/absolute/path/to/k6 python -B devops/k6/load/test_contract.py` con k6 **v2.4.0** (la versión fijada en CI) y Python 3.10 o posterior. La prueba escucha en un puerto efímero de `127.0.0.1`, usa datos de prueba desechables y no ejecuta perfiles de alta carga.

| Paso | Contrato o hallazgo en `main` de G13 |
|---|---|
| Creación | `POST /api/v1/solicitudes`; usa el JWT del cliente y una clave de idempotencia. Requiere un `201` y que el cliente coincida. |
| Consulta periódica de ofertas | `GET /api/v1/solicitudes/{id}/ofertas` devuelve todas las ofertas guardadas de la solicitud, sin filtrar por estado. k6 selecciona las ofertas pendientes de esa solicitud que corresponden a los conductores previstos en los datos de prueba. |
| Aceptación | Desde RF-5.5 (PR #12, `1e888d6`): `POST /api/v1/ofertas/{id}/responder` con el cuerpo que manda M3, `{solicitud_id, oferta_id, conductor_id, respuesta:"aceptado"}`. Requiere un `200` con `repetida: false`. La ruta anterior, `PATCH /api/v1/ofertas/{id}/respuesta`, ya no existe. |
| Verificación | En `main` (`1e888d6`) no hay una ruta `GET /api/v1/solicitudes/{id}` registrada, aunque la respuesta de creación incluye `Location`. Una lectura de las ofertas guardadas solo aporta evidencia parcial: el estado de la solicitud es `unknown` y la verificación no se da por válida. Si una revisión posterior permite consultar la solicitud guardada, se debe actualizar y volver a validar el adaptador. El perfil de carrera solo se admite en G04. |

## 1. Preparar los datos de prueba locales

Ejecute los comandos en Bash desde la raíz del repositorio. Requisitos: una aplicación local accesible por la interfaz de bucle local, una base de datos de prueba dedicada y limpia, y una instancia privada de WireMock que pueda servir las reglas generadas para la prueba de carga. Restablezca el entorno aislado a su estado inicial antes de cada ejecución; el ejecutor no aprovisiona ni restablece servicios. No use producción, dependencias compartidas ni un realm real de Keycloak. Use el binario independiente de k6 v2.4.0. Para generar los datos de prueba, use Python 3.10 o posterior con PyJWT y cryptography.

```bash
umask 077
export RUN_ROOT=/absolute/private/workspace/g13-smoke-1
mkdir -m 700 "$RUN_ROOT"
export KEYCLOAK_ISSUER='http://127.0.0.1:8089/realms/ds-2026-realm'
export KEYCLOAK_AUDIENCE=grupo-13
python -B devops/k6/load/prepare_fixtures.py --output "$RUN_ROOT" --count 1000 --seed m5-comparable-v1
```

Configure como emisor una URL a la que pueda acceder la **aplicación**. El emisor y la audiencia que usa la aplicación deben ser coherentes con el JWKS simulado. La instancia privada de WireMock debe servir las reglas generadas en `$RUN_ROOT/wiremock/mappings` en lugar de las predeterminadas, con las plantillas de respuesta habilitadas. Los IDs y las coordenadas generados a partir de la semilla proporcionan 1.000 clientes distintos y dos conductores distintos por VU; M4 los identifica por las coordenadas de origen. El simulador existente de M3 conserva el UUID compartido del vehículo. Mantenga `fixtures.json` en privado: no lo exponga mediante WireMock ni lo publique. Los tokens caducan al cabo de una hora; los tokens nuevos requieren su JWKS correspondiente. Tenga en cuenta la caché de la aplicación. No ejecute la prueba E2E existente con estos simuladores exclusivos de la prueba de carga.

**Artefactos privados:** use un directorio con permisos POSIX `0700` y `umask 077` para todos los archivos de la ejecución. En Windows nativo, verifique que la ACL heredada del directorio externo restrinja el acceso a quien ejecuta la prueba; `chmod` y `umask` no aplican las ACL de NTFS. Se recomienda usar WSL y ubicar el directorio privado dentro del directorio personal de Linux, no en `/mnt/c`. Mantenga los datos de prueba, registros y resúmenes fuera del repositorio; las reglas de exclusión son solo una protección adicional.

## 2. Ejecutar y revisar un escenario a la vez

Verifique que `/health/ready` confirme que la aplicación está lista y que la base de datos tenga las migraciones aplicadas y esté vacía. Registre el **SHA de la aplicación en ejecución**, no solo el de la copia local del repositorio; el ejecutor no puede verificar la revisión a partir de la API.

Solo se acepta un origen con `http://` o `https://` explícito en `127.0.0.1` o `[::1]`, sin nombre de host, ruta ni barra final. En una sesión nueva de Bash, elimine la configuración de proxy y de k6 heredada del entorno. No pase opciones de entorno que oculten o sustituyan la configuración de proxy del proceso. La inicialización rechaza variables de proxy, cambios efectivos en la resolución de hosts, TLS inseguro, consultas AIA de TLS y cambios en la configuración de redirecciones o del ritmo de ejecución.

```bash
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy no_proxy SSLKEYLOGFILE
for name in "${!K6_@}"; do unset "$name"; done
export NO_PROXY='127.0.0.1,::1'
printf '{}\n' > "$RUN_ROOT/k6-config.json"
k6 version  # Verifique que sea v2.4.0.
export BASE_URL=http://127.0.0.1:8000
export M5_COMMIT='<SHA completo de la aplicación en ejecución>' RUN_ID=g13-smoke-1
export FIXTURES_FILE="$RUN_ROOT/fixtures.json" SUMMARY_PATH="$RUN_ROOT/summary.json"
PROFILE=smoke TARGET_VUS=1 k6 run --config "$RUN_ROOT/k6-config.json" \
  --no-usage-report --summary-mode=compact --new-machine-readable-summary=false devops/k6/load/runner.js
# Serie temporal opcional: agregue --out "json=$RUN_ROOT/timeline.json"
```

Mantenga estas opciones en cada ejecución: `--new-machine-readable-summary=false` selecciona el formato anterior que recibe `handleSummary`; `--summary-mode=compact` mantiene habilitados los resúmenes. No sobrescriba la configuración de los escenarios ni use `--no-setup`, `--no-thresholds`, etiquetas de sistema adicionales o depuración HTTP.

Antes de aumentar la carga, exija el código de salida 0 y `strictPassed: true`. Revise y restablezca el entorno entre escenarios: revise el resumen y la telemetría disponible, espere un intervalo fijo y documentado para que termine el trabajo pendiente y tome una instantánea de solo lectura de la base de datos. Luego confirme que el estado inicial esté limpio y use un nuevo directorio y un nuevo ID de ejecución.

**El código bloquea las ejecuciones con más de 5 VU.** El adaptador actual no puede consultar el estado guardado de la solicitud, por lo que k6 bloquea la ejecución antes de leer `PREFLIGHT_SUMMARY`. Ningún archivo de verificación previa ni opción de diagnóstico puede habilitarla. Si un adaptador futuro permite consultar ese estado, se podrá considerar la habilitación explícita mediante el valor exacto de `ALLOW_HIGH_LOAD` para cada nivel, tras superar una verificación previa estricta de **1 VU** con el SHA y el origen exactos de la aplicación. No ejecute escenarios de alta carga como parte de estas verificaciones.

| Parámetro | Significado |
|---|---|
| `THINK_MIN_S`, `THINK_MAX_S` | Pausa con distribución uniforme de 2 a 5 segundos de forma predeterminada; se incluye en la latencia del flujo. |
| `MIN_ITERATION_S` | 2 segundos (enteros entre 1 y 30); k6 regula la duración de todas las iteraciones completadas, incluidas las que reciben un `429` rápido. El tiempo de espera adicional no se incluye en `m5_flow_ms`. |
| `HTTP_TIMEOUT_MS`, `OFFER_WAIT_MS`, `OFFER_POLL_MS` | 2000, 8000, 500; las solicitudes respetan plazos impuestos externamente y no siguen redirecciones. |
| `MAX_HTTP_ERROR_RATE`, `MAX_FLOW_P95_MS`, `MIN_VERIFIED_RATE` | Umbrales de carga opcionales. La latencia incluye los flujos que finalizaron con error, y la tasa de verificación se calcula sobre los flujos finalizados. |
| `SUMMARY_PATH` | Indique una ruta absoluta y privada. Si no se especifica, se usa `m5-g13-<RUN_ID>.json` en el mismo directorio que el archivo indicado por la ruta absoluta `FIXTURES_FILE`. |
| Perfil de carga | Ciclo cerrado: 1 minuto de aumento, 5 minutos de carga sostenida y 1 minuto de descenso, más un plazo acotado para finalizar de forma ordenada. |

## 3. Revisar los resultados locales

**Estado actual:** no hay resultados comparables de carga. G04 verificó 1/1 asignaciones con 1 VU y 5/5 con 5 VU; en la carrera separada, el ganador recibió `200`, el rival `409` y el `GET` final confirmó que la asignación ganadora quedó guardada. G13 sigue bloqueado en la prueba básica de 1 VU.

Registre el ID de ejecución, las revisiones de la aplicación y del ejecutor, la versión exacta de k6, el estado inicial y cómo se restableció, los intervalos UTC de ejecución y de espera posterior, el tráfico efectivo, los errores agrupados (incluidos los `429`), los percentiles del flujo y de HTTP y los resultados de negocio. Informe `verified/201`, `verified/attempted`, ofertas por `201`, aceptaciones por `201` y flujos interrumpidos. Las proporciones con denominador cero se registran como nulas. Ni `observed_pending` ni `unknown` representan trabajo pendiente en la base de datos. Después del intervalo de espera, registre la hora UTC y ejecute esta consulta de solo lectura en la base de datos dedicada de G13: `SELECT LOWER(estado) AS state, COUNT(*) AS n FROM solicitudes GROUP BY LOWER(estado);` Revise `pendiente` y `buscando` por separado. No deduzca el estado de la solicitud a partir de las ofertas únicamente.

Si OTel ya está activo en el entorno local, abra Grafana en `http://localhost:3000` (Explore o Drilldown), seleccione `m5-g13` y limite la vista al intervalo UTC de la ejecución. Revise las series disponibles de HTTP, CPU y memoria y correlacione las trazas y los registros mediante `X-Load-Run-Id`, `X-Request-Id` y `traceparent` por flujo, cuando la instrumentación los conserve. La prueba básica estricta muestra los IDs de correlación. G13 genera IDs nuevos para las solicitudes salientes a M4, así que verifique la propagación antes de afirmar que los datos se pueden correlacionar. La instrumentación de negocio de G13 solo cubre parte de los puntos de llamada: la aceptación y el rechazo (RF-5.5) todavía no registran métricas. Marque las señales que falten como no disponibles. Oculte la información sensible de los registros exportados y mantenga en privado los archivos sin procesar.
