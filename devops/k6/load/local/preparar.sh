#!/usr/bin/env bash
# Prepara el entorno local de las pruebas de carga de G13: red de Docker, MySQL con las tablas
# (crear_tablas.py), Redis, otel-lgtm (Grafana, Prometheus, Tempo y Loki) y la imagen de la app.
# Si algo ya existe, lo deja como está. Es el equivalente del preparar.sh de G04.
#
# uso: bash devops/k6/load/local/preparar.sh
#
# Las contraseñas de MySQL se generan al azar y quedan solo en la configuración del contenedor:
# no se escriben en archivos (RNF-06). escenario.sh las lee de ahí.
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$AQUI/../../../.." && pwd)"
RED=${RED:-m5ci}
MYSQL=${MYSQL:-g13-mysql}
REDIS=${REDIS:-g13-redis}
LGTM=${LGTM:-lgtm}
IMAGEN=${IMAGEN:-m5-g13:load}
export MSYS_NO_PATHCONV=1
ruta() { (cd "$1" && (pwd -W 2>/dev/null || pwd)); }
existe() { docker container inspect "$1" >/dev/null 2>&1; }
env_de() { docker inspect "$1" --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n "s/^$2=//p"; }

docker network inspect "$RED" >/dev/null 2>&1 || docker network create "$RED" >/dev/null

if ! existe "$MYSQL"; then
  docker run -d --name "$MYSQL" --network "$RED" \
    -e MYSQL_ROOT_PASSWORD="$(openssl rand -hex 16)" -e MYSQL_DATABASE=m5_db \
    -e MYSQL_USER=m5_user -e MYSQL_PASSWORD="$(openssl rand -hex 16)" \
    --health-cmd='mysqladmin ping -h 127.0.0.1 --silent' --health-interval=5s --health-retries=30 \
    mysql:8.4 >/dev/null
fi
docker start "$MYSQL" >/dev/null
timeout 180 bash -c "until docker exec $MYSQL mysqladmin ping -h 127.0.0.1 --silent >/dev/null 2>&1; do sleep 3; done"

# Redis, como en el compose del grupo (RNF-11: TTL de ofertas y candado de asignación).
existe "$REDIS" || docker run -d --name "$REDIS" --network "$RED" redis:7-alpine >/dev/null
docker start "$REDIS" >/dev/null

if ! existe "$LGTM"; then
  docker run -d --name "$LGTM" --network "$RED" -p 127.0.0.1:13000:3000 -p 127.0.0.1:13200:3200 \
    -p 127.0.0.1:19090:9090 grafana/otel-lgtm:0.41.2 >/dev/null
fi
docker start "$LGTM" >/dev/null

docker build -q -t "$IMAGEN" "$(ruta "$REPO")" >/dev/null
# Tablas con el script del grupo, desde la misma imagen.
docker run --rm --network "$RED" -e OTEL_SDK_DISABLED=true \
  -e MYSQL_HOST="$MYSQL" -e MYSQL_PORT=3306 -e MYSQL_USER=m5_user -e MYSQL_PASSWORD="$(env_de "$MYSQL" MYSQL_PASSWORD)" \
  -e MYSQL_DATABASE=m5_db "$IMAGEN" python crear_tablas.py
echo "Listo: red $RED, $MYSQL con las tablas, $REDIS, $LGTM (Grafana en http://127.0.0.1:13000) e imagen $IMAGEN."
