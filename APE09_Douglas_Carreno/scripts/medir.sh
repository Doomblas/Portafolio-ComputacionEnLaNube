#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p resultados-docker
docker build -f Dockerfile.single -t ape09-inventario:single .
docker build -f Dockerfile -t ape09-inventario:multi .
before=$(docker image inspect ape09-inventario:single --format '{{.Size}}')
after=$(docker image inspect ape09-inventario:multi --format '{{.Size}}')
awk -v a="$before" -v b="$after" 'BEGIN {
 printf "imagen,bytes,MB_decimales\nsingle,%d,%.2f\nmulti,%d,%.2f\nreduccion,%.2f%%\n",a,a/1000000,b,b/1000000,(a-b)/a*100
}' | tee resultados-docker/tamanos.csv
docker image ls ape09-inventario | tee resultados-docker/imagenes.txt
