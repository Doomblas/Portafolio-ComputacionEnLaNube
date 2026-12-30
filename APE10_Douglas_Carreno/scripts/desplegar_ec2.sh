#!/usr/bin/env bash
# Ejecutar EN la EC2 propia. No crea recursos AWS, solo el contenedor de este APE.
set -euo pipefail
if ! command -v docker >/dev/null; then
  echo "Instalando Docker en Amazon Linux 2023."
  sudo dnf install -y docker
fi
sudo systemctl enable --now docker
D=(sudo docker)
read -r -p "Imagen GHCR completa (ej. ghcr.io/doomblas/ape10-integrador:sha-...): " IMAGE
[[ "$IMAGE" == ghcr.io/* ]] || { echo "Se esperaba ghcr.io/..."; exit 1; }
read -r -p "Puerto HTTP publicado [80]: " HOST_PORT
HOST_PORT=${HOST_PORT:-80}
[[ "$HOST_PORT" =~ ^[0-9]+$ ]] && (( HOST_PORT >= 1 && HOST_PORT <= 65535 )) || { echo "Puerto inválido";exit 1; }
read -r -p "Endpoint privado RDS (sin https:// y sin puerto): " DB_HOST
[[ "$DB_HOST" =~ ^[a-zA-Z0-9.-]+\.rds\.amazonaws\.com$ ]] || { echo "Endpoint RDS no válido"; exit 1; }
read -r -p "Nombre de esquema [inventario]: " DB_NAME
DB_NAME=${DB_NAME:-inventario}
read -r -p "Usuario MySQL de aplicación: " DB_USER
read -r -s -p "Contraseña MySQL (no se muestra): " DB_PASSWORD; echo
[[ -n "$DB_USER" && -n "$DB_PASSWORD" ]] || { echo "Credenciales requeridas";exit 1; }
umask 077
mkdir -p "$HOME/.ape10"
ENVFILE="$HOME/.ape10/app.env"
TMP=$(mktemp "$HOME/.ape10/app.XXXXXX");trap 'rm -f "$TMP"' EXIT
printf '%s\n' "PORT=8080" "DB_ADDR=$DB_HOST:3306" "DB_NAME=$DB_NAME" "DB_USER=$DB_USER" "DB_PASSWORD=$DB_PASSWORD" "DB_TLS=verify" > "$TMP"
unset DB_PASSWORD
# Validar red y credenciales con un arranque efímero ANTES de sustituir el servicio.
"${D[@]}" pull "$IMAGE"
# El propio binario inicializa el esquema y la prueba tiene un puerto de loopback.
TEST=$("${D[@]}" run -d --env-file "$TMP" -p 127.0.0.1::8080 "$IMAGE")
cleanup(){ "${D[@]}" rm -f "$TEST" >/dev/null 2>&1 || true; rm -f "$TMP"; }
trap cleanup EXIT
TESTADDR=$("${D[@]}" port "$TEST" 8080/tcp | head -1) || { "${D[@]}" logs "$TEST";exit 1; }
ok=0
for i in $(seq 1 30); do
 if curl -fsS --max-time 3 "http://$TESTADDR/health"; then ok=1;break;fi
 sleep 2
done
if [[ "$ok" != 1 ]]; then "${D[@]}" logs "$TEST" || true; echo "No se modificó el servicio existente.";exit 1;fi
"${D[@]}" rm -f "$TEST" >/dev/null
trap 'rm -f "$TMP"' EXIT
# Reemplazar solo el contenedor dedicado a APE10, nunca otros proyectos.
if "${D[@]}" container inspect ape10-api >/dev/null 2>&1; then
 label=$("${D[@]}" inspect --format '{{index .Config.Labels "com.unl.lab"}}' ape10-api)
 [[ "$label" == ape10 ]] || { echo "El nombre ape10-api pertenece a otro proyecto; salida.";exit 1; }
 "${D[@]}" rm -f ape10-api
fi
mv "$TMP" "$ENVFILE";chmod 600 "$ENVFILE"
# Si hay otro servicio en 80, no detenerlo; seleccionar otro puerto y ajustar SG.
"${D[@]}" run -d --name ape10-api --label com.unl.lab=ape10 --restart unless-stopped \
 --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 256m --cpus 0.5 \
 --env-file "$ENVFILE" -p "$HOST_PORT:8080" "$IMAGE"
for i in $(seq 1 30);do
 if curl -fsS --max-time 3 "http://127.0.0.1:$HOST_PORT/health";then echo; "${D[@]}" ps --filter name=ape10-api;exit 0;fi
 sleep 2
done
"${D[@]}" logs ape10-api
exit 1
