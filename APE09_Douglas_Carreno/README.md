# APE N.º 09 — Contenedores multi-stage y Docker Compose

**Universidad Nacional de Loja · Carrera de Computación**  
**Estudiante:** Douglas Andrey Carreño Pardo | **Ciclo:** 6to A  
**Asignatura:** Computación en la Nube · Unidad 02  
**Docente:** Cristian Ramiro Narváez Guillén

## 1. Objetivo

Empaquetar un servicio de inventario HTTP con Go 1.24.11 en dos variantes de imagen (single-stage y multi-stage) y orquestarlo con Redis 7.4.7 como base de datos clave-valor persistente. No se requieren dependencias Go de terceros.

```text
Host curl (127.0.0.1:8080)
        │ HTTP
        ▼
   app (Go :8080) ── TCP/RESP ──► db (Redis :6379)
   └────────── red bridge servicio ────────────┘
                                     │ /data
                                     ▼
                                datos-redis
```

El usuario de la API puede registrar y consultar productos. Redis guarda el JSON en la clave `ape09:item:<id>`. AOF está habilitado, con sincronización cada segundo. Redis no publica ningún puerto en el host. Esta configuración es de laboratorio: en producción se requieren autenticación, TLS, control de acceso y respaldos.

## 2. Requisitos

- Docker Engine o Docker Desktop activo y Docker Compose v2 (comando `docker compose`).
- Git, Bash, curl y acceso al registro Docker Hub. En Windows se recomienda WSL2 o Git Bash; para pruebas automatizadas se recomienda Linux.
- Puerto 8080 libre (se puede cambiar con `HOST_PORT`).

En la raíz del repositorio:

```bash
docker version
docker compose version
cp .env.example .env
docker compose config
```

## 3. Construir y medir las imágenes

```bash
bash scripts/medir.sh
```

El script ejecuta, de forma equivalente:

```bash
docker build -f Dockerfile.single -t ape09-inventario:single .
docker build -f Dockerfile -t ape09-inventario:multi .
docker image ls ape09-inventario
docker image inspect ape09-inventario:single --format '{{.Size}}'
docker image inspect ape09-inventario:multi --format '{{.Size}}'
```

La variante single conserva el SDK de Go y fuentes. La multi utiliza una fase builder que compila la misma aplicación con CGO deshabilitado y una fase runtime `scratch` que copia únicamente el binario. Ambas aplican las mismas opciones de compilación. La aplicación final se ejecuta como UID/GID 65532. `EXPOSE 8080` documenta el puerto interno; la publicación efectiva la realiza Compose.

El script escribe el tamaño de cada imagen, en bytes y MB decimales, y la reducción porcentual en `resultados-docker/tamanos.csv`.

```text
Reducción (%) = (tamaño_single - tamaño_multi) / tamaño_single × 100
```

## 4. Levantar la aplicación

```bash
docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:8080/health
```

Ejemplo de respuesta: `{"db":"redis","status":"ok"}`.

Compose usa una red bridge propia llamada `servicio`; el servicio app resuelve `db` por DNS interno y usa `REDIS_ADDR=db:6379`. El volumen nombrado `datos-redis` se monta en `/data` y no desaparece al ejecutar `docker compose down` sin `-v`. El healthcheck de Redis controla el arranque de la API; el de la API comprueba que HTTP y Redis respondan.

| Variable | Valor por defecto | Función |
|---|---|---|
| `PORT` | 8080 | Puerto interno de escucha de la API |
| `REDIS_ADDR` | db:6379 | Dirección de Redis dentro de la red |
| `HOST_PORT` | 8080 | Puerto publicado exclusivamente en 127.0.0.1 |

## 5. Comprobar API, logs y exec

Utiliza un ID nuevo si repetiste la práctica. Si cambiaste el puerto, reemplaza 8080 en las URL.

```bash
ID="lab-$(date +%s)"
curl -i -H 'Content-Type: application/json' \
  -d "{\"id\":\"$ID\",\"nombre\":\"Teclado\",\"cantidad\":12}" \
  http://127.0.0.1:8080/api/items
curl -i "http://127.0.0.1:8080/api/items/$ID"
docker compose logs --tail 40 app db
docker compose exec app /app health
docker compose exec db redis-cli GET "ape09:item:$ID"
```

Se espera HTTP 201 al crear y HTTP 200 al consultar. Si se repite el ID se obtiene 409, un JSON incorrecto da 400 y un ID no registrado da 404.

La imagen scratch no contiene shell; por eso se ejecuta directamente `/app health` en vez de `/bin/sh`. En Redis se ejecuta `redis-cli`.

**ENTRYPOINT** fija el ejecutable `/app`; **CMD** añade el argumento por defecto `serve`. Al ejecutar la imagen sin argumentos, Docker lanza `/app serve`; si se pasa otro argumento al contenedor, este sustituye `serve` sin cambiar `/app`. El subcomando `health` se utiliza sobre un contenedor activo mediante `docker compose exec app /app health`.

## 6. Comprobar persistencia y red

```bash
docker compose down
docker compose up -d --wait
curl -fsS "http://127.0.0.1:8080/api/items/$ID"
docker compose ps
docker network ls
docker volume ls
```

La consulta debe devolver el mismo JSON. Ejecutar `docker compose down` elimina contenedores y red, pero conserva el volumen. La comprobación automatizada recrea sus propios recursos bajo el proyecto `ape09`:

```bash
bash scripts/verificar.sh
```

Si levantaste la aplicación manualmente, ejecuta primero `docker compose down` para que el puerto esté libre.

Este script comprueba configuración, estado, creación/lectura, duplicado, logs, exec, red, volumen y recuperación de un dato. Sus comandos guardan la salida en `resultados-docker/verificacion.log`. El servicio queda activo para inspección.

Para detener:

```bash
docker compose down
docker compose -p ape09 down
```

Para eliminar además los datos **de esta práctica**, cuando no se necesiten: `docker compose -p ape09 down -v`. No ejecutar si se desea conservar el inventario.

## 7. Evidencias de la ejecución disponible (30/12/2026)

Se compiló Go y se realizó una prueba de integración contra Redis 7.4.7 real, ejecutando ambos como procesos nativos de Linux. Se comprobó persistencia AOF después de detener y reiniciar ambos procesos. Docker Compose v2.40.3 validó el archivo con `config`; el Docker Engine no pudo crear su socket Unix en el entorno de ejecución. **No se afirma haber levantado contenedores Docker o red/volumen Docker en este entorno.**

También se generaron dos imágenes reales en formato OCI, usando las capas verificadas por SHA-256 de la base oficial Go para linux/amd64, el código y el binario estático compilado. Se validó cada blob y diff ID. La imagen single conserva la base, fuentes y binario, mientras que la multi conserva solo el binario. La métrica suma el tamaño de los blobs de capa, sin metadatos; se reporta comprimida y descomprimida. No equivale a una salida de `docker image inspect`.

| Imagen | Capas | Capas comprimidas (bytes) | Tar de capas descomprimidas (bytes) |
|---|---:|---:|---:|
| single | 7 | 86 010 131 | 280 993 280 |
| multi | 1 | 2 727 720 | 6 553 600 |
| Reducción | | 96,83 % | 97,67 % |

La comparación descomprimida corresponde a 280,99 MB frente a 6,55 MB (MB decimales). Los tamaños de Docker pueden variar según el backend de construcción y los metadatos. La medición alternativa puede reproducirse con Go 1.24.11 y Python 3.10+:

```bash
python3 scripts/medir_oci.py --output /tmp/ape09-oci
```

Esta descarga las capas base, compila y crea dos layouts OCI completos en `/tmp/ape09-oci/single` y `/tmp/ape09-oci/multi`, verificando sus hashes. Para repetir la integración nativa con Go y Redis instalados:

```bash
CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o app .
python3 scripts/verificar_local.py --app ./app
```

| Evidencia | Contenido |
|---|---|
| `evidencias/entorno.txt` | Versiones, limitación del daemon y validación de Compose |
| `evidencias/compose-validado.yml` | Configuración resuelta por Compose |
| `evidencias/pruebas-locales.txt` | Pruebas HTTP, Redis, comando health, persistencia y logs reales |
| `evidencias/medicion-oci.json` | Medición exacta y digests de las imágenes OCI |
| `evidencias/validaciones.txt` | Binario estático, hashes y validación de sintaxis |

## 8. Contenedores frente a máquinas virtuales

| Criterio | Contenedor | Máquina virtual |
|---|---|---|
| Virtualización | Procesos aislados que comparten el kernel del host | Hardware virtualizado y SO invitado propio |
| Despliegue | Imagen por servicio; inicio normalmente más rápido | Arranque del sistema operativo huésped |
| Consumo | Menor sobrecarga habitual, no garantizada | Mayor sobrecarga habitual por SO y memoria |
| Aislamiento | Depende del kernel, namespaces y cgroups | Frontera del hipervisor, distinta y normalmente más fuerte |
| Uso en nube | Microservicios, CI/CD y escalado | Aislamiento de cargas, SO heterogéneos y servidores completos |

En el ABP se pueden combinar ambas tecnologías: ejecutar los contenedores de la aplicación en una VM EC2, con datos persistentes y una base de datos administrada cuando corresponda.

## 9. Publicar el repositorio Git

El proyecto incluye un repositorio Git local. Crea un repositorio vacío en tu cuenta de GitHub (sin README inicial) y publica la rama:

```bash
git status
git log --oneline
git remote add origin https://github.com/TU_USUARIO/APE09-Contenedores.git
git push -u origin main
```

Sustituye `TU_USUARIO` por tu cuenta. El repositorio no contiene credenciales; no agregar `.env` ni datos privados.

## Referencias

- Docker, [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/).
- Docker, [Dockerfile reference](https://docs.docker.com/reference/dockerfile/).
- Docker, [Compose networking](https://docs.docker.com/compose/how-tos/networking/).
- Docker, [What is a container?](https://docs.docker.com/learn/content/what-is-a-container/).
- Redis, [Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/).
