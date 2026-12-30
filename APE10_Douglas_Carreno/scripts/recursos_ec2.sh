#!/usr/bin/env bash
# Ejecutar en EC2 mientras el contenedor esté activo. No vuelca variables de entorno.
set -euo pipefail
date -Is
sudo docker ps --filter name=ape10-api
sudo docker stats --no-stream ape10-api
sudo docker image ls --filter reference='ghcr.io/*'
free -h
df -h /
sudo docker logs --tail 30 ape10-api
