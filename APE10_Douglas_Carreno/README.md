# APE N.º 10 — Laboratorio integrador: EC2 + RDS MySQL

**Universidad Nacional de Loja | Carrera de Computación | 6to A**  
**Estudiante:** Douglas Andrey Carreño Pardo  
**Docente:** Cristian Ramiro Narváez Guillén  
**Asignatura:** Computación en la Nube — Unidad 02

## Objetivo y continuidad del APE 09

Desplegar la aplicación de inventario [APE 09](https://github.com/Doomblas/APE09-Contenedores) en una EC2 pública, con datos en Amazon RDS MySQL privado. En el APE 09 se usó Redis; como RDS no ofrece Redis como motor relacional, se conserva la API HTTP de inventario (mismas rutas y estructura JSON) y se reemplaza la persistencia por MySQL 8.4. Se mantiene Docker multi-stage, binario estático, ejecución sin root y diagnóstico `/app health`. Se usa TLS 1.2+ con validación de identidad del servidor y CA oficial incorporada, consultas parametrizadas y una cuenta MySQL específica.

**Alcance comprobado el 30/12/2026:** se ejecutaron pruebas reales de Go con MySQL Community 8.4.7 nativo, incluido TLS con CA de prueba, rechazo de CA no confiable y recuperación de datos. La región, EC2 y RDS históricos provienen del informe APE 08 (24/12/2026). No existe una sesión AWS Academy activa en este entorno ni Docker Engine; por tanto, la publicación GHCR, el despliegue en EC2/RDS, la URL remota y las métricas de CloudWatch requieren completar la ejecución en tu Learner Lab. No se inventan identificadores, URL operativa ni métricas de AWS.

## 1. Topología

```text
Cliente/ingeniero (HTTP, datos ficticios de laboratorio)
            │ TCP 80 (o puerto autorizado)
            ▼
  Internet Gateway (ruta pública)
 ┌────────────── VPC (Lab VPC 10.0.0.0/16, referencia APE08) ────────────────┐
 │ Subred pública 2 (us-east-1b; verificar CIDR)                │
 │ EC2 Amazon Linux 2023 ─ Docker / API Go :8080 [App SG]                  │
 │       ▲ pull GHCR por HTTPS                 │ TLS MySQL TCP 3306        │
 │                                              ▼                          │
 │ Subred privada 2 (10.0.3.0/24, us-east-1b)  RDS MySQL Single-AZ [DB SG] │
 │ Subred privada 1 (10.0.1.0/24, us-east-1a)  DB subnet group             │
 │ RDS: PubliclyAccessible=false; entrada exclusiva desde App SG :3306     │
 └─────────────────────────────────────────────────────────────────────────┘
```

El diagrama anterior documenta el diseño objetivo a partir de la topología histórica, no una inspección de recursos activos del APE 10. AWS no necesita NAT para la comunicación EC2↔RDS dentro de una VPC. La EC2 pública puede descargar la imagen por Internet. Si el NAT del APE 08 todavía existe, no elimines recursos compartidos: contabiliza su costo según corresponda.

## 2. Publicar repositorio e imagen

Crea un repositorio vacío **público** en GitHub con el nombre `APE10-Integrador` (sin README, licencia ni gitignore inicial). Desde PowerShell, dentro de esta carpeta:

```powershell
git status
git remote add origin https://github.com/Doomblas/APE10-Integrador.git
git push -u origin main
```

El ZIP incluye un historial Git local; no se requiere `git init`. El flujo `.github/workflows/publicar.yml` ejecuta la prueba HTTP de Compose, construye la imagen multi-stage para linux/amd64 y publica `ghcr.io/doomblas/ape10-integrador:latest` y un tag inmutable por commit (`sha-<commit>`). Verifica que el workflow termine correctamente en Actions. En Packages, abre el paquete GHCR y cambia **su visibilidad** a Public si no lo fuera: el repositorio público no garantiza que el paquete también lo sea.

Si deseas construir y publicar manualmente, con Docker activo y autenticación propia:

```bash
docker build -t ghcr.io/doomblas/ape10-integrador:latest .
docker login ghcr.io
docker push ghcr.io/doomblas/ape10-integrador:latest
```

Existe además un archivo comprimido de imagen en `artefactos/` incluido en el ZIP pero excluido del repositorio para evitar objetos binarios innecesarios. Se ensambló desde el binario Go estático y se verificaron sus hashes, sin ejecutar el daemon Docker. Opcionalmente intenta cargarlo en Docker:

```bash
docker load -i artefactos/ape10-inventario-linux-amd64.tar.gz
docker tag ape10-inventario:local ghcr.io/doomblas/ape10-integrador:latest
docker push ghcr.io/doomblas/ape10-integrador:latest
```

Ante incompatibilidad de carga, utiliza el Dockerfile o GitHub Actions. Prefiere en EC2 el tag SHA registrado por GitHub Actions.

## 3. Preparar los recursos de AWS Academy

Inicia Learner Lab, selecciona `us-east-1` y ubica los recursos previamente utilizados: Web Server 1 (EC2), `ape08-mysql` (RDS MySQL, db.t3.micro, Single-AZ, 20 GiB gp3 en el APE 08). Sus identificadores y endpoint pueden haber cambiado o desaparecido al cerrar el Lab. Verifica la cuenta/región; **no compartas credenciales ni tokens**.

En un entorno con AWS CLI autorizado (CloudShell si está habilitado) y Python 3, clona el repositorio y ejecuta:

```bash
git clone https://github.com/Doomblas/APE10-Integrador.git
cd APE10-Integrador
aws sts get-caller-identity --query Arn --output text
aws ec2 describe-instances --region us-east-1 --query 'Reservations[].Instances[].[InstanceId,State.Name,PublicIpAddress,SubnetId,InstanceType]' --output table
aws rds describe-db-instances --region us-east-1 --query 'DBInstances[].[DBInstanceIdentifier,DBInstanceStatus,Engine,PubliclyAccessible]' --output table
```

Una vez identificados, define valores reales:

```bash
read -rp "ID de EC2: " EC2_ID
read -rp "ID de RDS: " DB_ID
python3 scripts/verificar_aws.py --ec2 "$EC2_ID" --rds "$DB_ID"
```

La comprobación exige EC2 running con IPv4 pública y ruta IGW, RDS disponible MySQL privado, misma VPC, dos AZ y ruta privada sin IGW, reglas **exclusivamente TCP 3306 desde security group(s) de la EC2**. También confirma que el SG de EC2 permite el puerto solicitado. No modifica reglas; guarda inventario efectivo y comprobaciones en `evidencias/aws/topologia.json`. Si devuelve código 2, corrige las comprobaciones falsas antes de desplegar desde la consola. Verifica manualmente también NACL, conexión de salida, DNS y que el SG de aplicación esté reservado a sus instancias autorizadas.

En EC2 habilita HTTP 80 desde los CIDR del evaluador. Si el puerto 80 está ocupado por el servidor anterior, utiliza 8080 y permite TCP 8080 en el SG; ejecuta `verificar_aws.py --port 8080`. No abras MySQL a Internet. SSH solo desde IP de administración o acceso autorizado de AWS.

**Si ya no existen los recursos:** se incluye `infra/alternativa-cloudformation.yml`, que crea una VPC independiente 10.10.0.0/16 con EC2 t3.micro pública, 2 subredes privadas y RDS MySQL db.t3.micro Single-AZ, sin NAT. Es opcional y facturable; utiliza la consola CloudFormation para subir el archivo, introducir credenciales propias en parámetros NoEcho (no en Git), seleccionar key pair y CIDRs y revisar los permisos/costo antes de crear. El template se comprobó con cfn-lint; el aviso W1011 recomienda referencias dinámicas para secretos, preferibles en producción; aquí NoEcho se usa por compatibilidad de laboratorio. No se ejecutó en AWS. Si el Learner Lab no admite CloudFormation, usa la consola para recrear la topología según el diagrama. La eliminación del stack guarda snapshot de RDS; inspecciona y conserva o elimina ese snapshot explícitamente si ya no lo necesitas.

## 4. Preparar esquema y usuario en la RDS

Conéctate a la EC2 por EC2 Instance Connect si está habilitado, o SSH autorizado. Clona allí el repositorio:

```bash
sudo dnf install -y git mariadb105
git clone https://github.com/Doomblas/APE10-Integrador.git
cd APE10-Integrador
read -rp "Endpoint RDS: " RDS_ENDPOINT
MYSQL_HISTFILE=/dev/null mysql -h "$RDS_ENDPOINT" -P 3306 -u admin -p \
  --ssl-ca=certs/global-bundle.pem --ssl-verify-server-cert
```

Para el stack alternativo, el usuario maestro se llama `labadmin`. El endpoint es DNS, no URL, y la contraseña se introduce de forma interactiva. En el cliente SQL:

```sql
CREATE DATABASE IF NOT EXISTS inventario CHARACTER SET utf8mb4;
CREATE USER 'ape10_app'@'%' IDENTIFIED BY 'REEMPLAZAR_CON_SECRETO_PROPIO' REQUIRE SSL;
GRANT SELECT, INSERT, CREATE ON inventario.* TO 'ape10_app'@'%';
SHOW GRANTS FOR 'ape10_app'@'%';
SHOW SESSION STATUS LIKE 'Ssl_cipher';
EXIT;
```

Elige una contraseña robusta diferente a la de administración. Si ese usuario ya existe, no lo recrees ni cambies sin confirmar; usa otro dedicado al APE. El símbolo `%` se limita por la SG privada y REQUIRE SSL. El esquema separa los datos de los anteriores (`ape08db`); el código permite apuntar a ese esquema existente si se prepara explícitamente. El binario crea la tabla `items` cuando inicia. En un entorno más estricto, un administrador realiza la migración y se retira CREATE después de adaptar la inicialización.

## 5. Desplegar en EC2

En la EC2 ejecuta:

```bash
bash scripts/desplegar_ec2.sh
```

Introduce la imagen GHCR publicada, puerto autorizado, endpoint privado, esquema, usuario dedicado y contraseña sin eco. El script instala Docker si falta, descarga imagen, prueba temporalmente conexión TLS+HTTP en puerto loopback, y solo sustituye un contenedor llamado ape10-api que pertenezca al laboratorio. Guarda las variables en `~/.ape10/app.env` con permisos 600. Docker lo ejecuta sin root, con límites 256 MiB y 0,5 CPU, filesystem de solo lectura, healthcheck y reinicio automático. **No subas ese archivo a Git.** Si el paquete GHCR es privado, autentícate usando `sudo docker login ghcr.io` primero con un token autorizado; no pegues el token en comandos ni capturas.

```bash
sudo docker ps --filter name=ape10-api
sudo docker exec ape10-api /app health
sudo docker logs --tail 30 ape10-api
```

## 6. Demostración y pruebas de extremo a extremo

Desde un cliente externo con acceso al puerto publicado, usa la IP pública tomada de EC2. Para 8080 añade `:8080`.

```bash
read -rp "URL de EC2 (http://IP:puerto): " URL
python3 scripts/verificar_http.py "$URL" | tee evidencia-http.txt
```

El script comprueba health, creación 201, lectura 200, duplicado 409 y faltante 404, y devuelve una **URL de demostración de un registro real**. Abre las rutas impresas en un navegador y registra la URL /health y /api/items/<id>. Reinicia exclusivamente la aplicación (`sudo docker restart ape10-api`) y repite GET al mismo ID: los datos deben persistir en RDS, separado del ciclo de vida del contenedor. Captura pantalla/video del flujo externo y de la consola RDS mostrando Public access: No y SG 3306 desde App SG. **No grabes contraseñas, tokens o variables de entorno**. HTTP público es para una práctica de datos ficticios: producción necesita HTTPS y autenticación de la API.

Una IP pública dinámica puede cambiar; para la entrega usa un video si no puedes mantener activa la sesión. No declares una URL funcionando si el laboratorio fue cerrado.

## 7. Uso de recursos y costo

En EC2, mientras se realizan solicitudes:

```bash
bash scripts/recursos_ec2.sh | tee evidencia-recursos.txt
```

Desde AWS CLI autorizado, tras generar tráfico y esperar algunos intervalos:

```bash
python3 scripts/metricas_aws.py --ec2 "$EC2_ID" --rds "$DB_ID" --minutes 60
```

El script recoge métricas CloudWatch de EC2 (CPU, NetworkIn/Out) y RDS (CPU, conexiones, memoria y almacenamiento libres), guardando los datapoints y tiempos; si no hay datos, registra **sin datos**, no cero. Registra uso del contenedor (docker stats), disco y RAM de EC2 vía script. Ninguna evidencia CloudWatch fue producida en este entorno.

Estimación us-east-1, 730 horas, On-Demand, Linux, 10 GiB EBS gp3, 20 GiB RDS gp3 y una IPv4 pública:

| Componente | Cantidad | Tarifa USD | USD/mes |
|---|---:|---:|---:|
| EC2 t3.micro | 730 h | 0,0104/h | 7,59 |
| EBS gp3 | 10 GB-mes | 0,080/GB-mes | 0,80 |
| RDS MySQL db.t3.micro Single-AZ | 730 h | 0,017/h | 12,41 |
| RDS gp3 | 20 GB-mes | 0,115/GB-mes | 2,30 |
| IPv4 pública EC2 | 730 h | 0,005/h | 3,65 |
| **Total** | | | **26,75** |

Si el NAT zonal histórico queda dedicado a esta arquitectura, añade 32,85 USD/mes + 3,65 USD IPv4 NAT + 0,045 USD/GB procesado: total base **63,25 USD/mes** sin tráfico NAT. Se excluyen impuestos, créditos, tráfico facturable (Internet/inter-AZ), almacenamiento adicional de respaldos, créditos CPU excedentes, registros adicionales y servicios no representados. Es estimación, no factura del Learner Lab. Ajusta cantidades con el inventario efectivo.

```bash
python3 scripts/costos.py
python3 scripts/costos.py --nat --nat-gb 10 --output evidencias/costos-con-nat.csv
```

Tarifas revisadas el 30/12/2026; RDS: lista oficial AWS Price List, fecha de publicación 18/12/2026. Extracto con SKU en `evidencias/precios-rds-aws.json`.

## 8. Validación local reproducible

Con Docker activo (solo local):

```bash
cp .env.example .env
# Editar .env con contraseñas de prueba propias.
docker compose up -d --build --wait
python3 scripts/verificar_http.py http://127.0.0.1:8080
docker compose down
```

Para prueba nativa como la ejecutada en el entorno disponible, usa una distribución binaria MySQL 8.4, Go 1.24.11 y OpenSSL:

```bash
go test -v ./...
CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o app .
python3 scripts/verificar_local.py --mysql-home /ruta/mysql --app ./app
```

La prueba crea un MySQL temporal por TCP y TLS, comprueba rechazo de certificado ajeno, inserción y lectura, duplicados, inputs inválidos, 404 y persistencia tras reinicio. La prueba local no acredita aislamiento de red AWS.

| Evidencia | Contenido |
|---|---|
| evidencias/pruebas-locales.txt | Integración Go y MySQL real (TLS, persistencia, logs, recursos locales) |
| evidencias/pruebas-unitarias.txt | Validaciones de API y configuración |
| evidencias/imagen.json | Hashes y tamaños del binario y archivo de imagen portable |
| evidencias/costos.csv / costos-con-nat.csv | Estimaciones reproducibles |
| evidencias/precios-rds-aws.json | Extracto de la lista oficial de precios regionales |
| evidencias/validaciones.txt | Comprobaciones estáticas de artefactos |
| evidencias/aws/ | Se genera en tu entorno AWS; no se incluye como evidencia preexistente |

## 9. Cierre

Mantén la demostración activa solo el tiempo autorizado. Detén y elimina únicamente el contenedor de este APE al terminar la demostración (`sudo docker rm -f ape10-api`), protege/elimina el archivo de credenciales cuando ya no se use, y detén o elimina EC2/RDS solo si son recursos propios y no se necesitan para evaluar o para otros APE. Revisa volúmenes, snapshots, IPs públicas y NAT para evitar costos; CloudFormation conserva el snapshot de DB al borrar el stack. No borres recursos compartidos.

## Referencias

- AWS, [RDS - DB instances in a VPC](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html).
- AWS, [RDS TLS para MySQL](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/MySQL.Concepts.SSLSupport.html).
- AWS, [EC2 T3 pricing](https://aws.amazon.com/ec2/instance-types/t3/).
- AWS, [RDS Price List regional (us-east-1)](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json).
- AWS, [EBS pricing](https://aws.amazon.com/ebs/pricing/).
- AWS, [VPC pricing](https://aws.amazon.com/vpc/pricing/).
