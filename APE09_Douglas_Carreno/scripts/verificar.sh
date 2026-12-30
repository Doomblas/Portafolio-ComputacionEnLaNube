#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p resultados-docker
# --project-name separa los recursos de esta prueba de otros proyectos.
export COMPOSE_PROJECT_NAME=ape09
export HOST_PORT="${HOST_PORT:-8080}"
BASE="http://127.0.0.1:$HOST_PORT"
C=(docker compose)
exec > >(tee resultados-docker/verificacion.log) 2>&1
set -x
docker version
docker compose version
"${C[@]}" config
"${C[@]}" up -d --build --wait
"${C[@]}" ps
curl --fail --show-error --silent "$BASE/health"; echo
id="lab-$(date +%s)-$$"
expected="{\"id\":\"$id\",\"nombre\":\"Teclado\",\"cantidad\":12}"
created=$(curl --fail --show-error --silent -H 'Content-Type: application/json' -d "$expected" "$BASE/api/items")
test "$created" = "$expected"
test "$(curl --fail --show-error --silent "$BASE/api/items/$id")" = "$expected"
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d "$expected" "$BASE/api/items")" = 409
"${C[@]}" exec -T app /app health
"${C[@]}" exec -T db redis-cli GET "ape09:item:$id"
"${C[@]}" logs --no-color app db
docker network inspect ape09_servicio --format '{{.Driver}}'
docker volume inspect ape09_datos-redis --format '{{.Name}}'
# Recrear los contenedores sin eliminar el volumen.
"${C[@]}" down
"${C[@]}" up -d --wait
test "$(curl --fail --show-error --silent "$BASE/api/items/$id")" = "$expected"
"${C[@]}" ps
printf 'OK: API, Redis, registro duplicado, red, volumen y persistencia.\n'
