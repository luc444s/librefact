# Despliegue Docker

Stack de cinco servicios en un solo `docker-compose.yml`:

- `app`: nginx + FastAPI en un solo contenedor (`http://localhost:8098`).
- `db`: PostgreSQL 16 con volumen persistente.
- `greenter-adapter`: adaptador PHP/Greenter en `:8099` (interno).
- `sunat-worker`: worker Rust de trabajos fiscales (interno, health `:9108`).
- `r2-archiver`: archivador Rust de artefactos fiscales en Cloudflare R2
  (interno, health `:9118`, desactivado por defecto).

## Arranque

```bash
docker compose up -d --build
```

Los secretos internos de plataforma (`JWT`, worker token, pepper Nubefact y
clave GRE) se generan una sola vez al primer arranque dentro del volumen
`runtime_secrets`. `app`, `sunat-worker` y `greenter-adapter` comparten ese
volumen; no necesitas declararlos en `app.env` ni en `.env`.

También puedes pre-generarlos en el host si lo prefieres:

```bash
python3 scripts/bootstrap-env.py
npm run bootstrap:check
```

La primera vez el contenedor `app`:

1. espera a PostgreSQL,
2. aplica las migraciones core con Alembic,
3. crea el tenant demo, el usuario admin y los permisos,
4. migra y habilita los plugins configurados,
5. arranca nginx y uvicorn.

Credenciales iniciales: se toman de `SYSTUTOR_SEED_ADMIN_*`. Cámbialas en
`.env` antes del primer arranque en producción.

## Variables

Usa el único ejemplo de producción, `.env.example` en la raíz del repo.
Reemplaza los valores `change-me` que no genera el bootstrap, especialmente
`POSTGRES_PASSWORD` y `SYSTUTOR_SEED_ADMIN_PASSWORD`.

El bootstrap de runtime gestiona dentro del volumen `runtime_secrets`:

- `SYSTUTOR_JWT_SECRET_KEY`
- `NUBEFACT_TOKEN_PEPPER`
- `LIBREFACT_GRE_SECRET_KEY`
- `LIBREFACT_FISCAL_WORKER_TOKEN` (compartido entre `app` y `sunat-worker`)

Si defines alguno en `app.env`/`.env`, se respeta y se copia al volumen. Si no,
se genera. No borres ni recrees el volumen `runtime_secrets` sin un plan de
rotación: invalidarías sesiones, hashes de tokens Nubefact o credenciales GRE
cifradas.

Otras variables importantes:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `APP_PORT` (por defecto `8098`)
- `SYSTUTOR_SEED_*`
- `SYSTUTOR_ENABLED_PLUGINS`

## Entorno fiscal: sin valores implícitos

El entorno fiscal es propiedad del despliegue. La app y el adaptador ya no
eligen un entorno por defecto: si falta la variable, fallan cerrado.

- `LIBREFACT_SUNAT_ENV=BETA|PRODUCTION` — emisión de facturas, boletas y notas.
- `LIBREFACT_GRE_ENVIRONMENT=BETA|PRODUCTION|...` — guías de remisión.
- `LIBREFACT_ALLOW_PRODUCTION=1` — el adaptador exige esta habilitación
  explícita para emitir en `PRODUCTION`; sin ella responde
  `PRODUCTION_NOT_ALLOWED`.

`BETA` en GRE significa **sandbox de Nubefact**, no el beta de SUNAT
producción. Cambiar cualquiera de estas variables requiere recrear los
contenedores (`docker compose up -d --force-recreate app greenter-adapter`);
`restart` no recarga `env_file`.

Los certificados, credenciales GRE y caché de tokens se comparten mediante el
host bind `./secrets` montado en `/app/secrets`. Puede empezar vacío: el
certificado no es requisito de arranque y se sube después desde Configuración.
El bind se conserva para que esos archivos sobrevivan a la recreación del
contenedor.

Para que esos archivos no queden como `root` (y el adaptador local de dev pueda
leerlos), configura `DOCKER_UID`/`DOCKER_GID` en `.env` con el UID/GID de tu
usuario (`id -u` / `id -g`). El entrypoint de `greenter-adapter` ajusta el
owner de `./secrets/gre` y `./secrets/sunat` al arrancar y periódicamente.

## Binarios Rust precompilados

`sunat-worker`, `r2-archiver` y `fiscal-public-api` ya no compilan Rust dentro
de Docker en producción. Sus Dockerfiles descargan el binario release
`x86_64-unknown-linux-gnu` y `SHA256SUMS` de una GitHub Release y verifican el
hash antes de instalarlo. La etiqueta se controla con `RUST_BINARIES_TAG`
(default `build-20261231`; cámbiala en `.env` al desplegar una release nueva).

Comportamiento:

1. Crea y empuja un tag (`git tag v2026.12.31 && git push origin v2026.12.31`).
2. El workflow `.github/workflows/rust-binaries.yml` compila los tres crates en
   Debian bookworm, genera `SHA256SUMS` y publica la GitHub Release con los tres
   binarios.
3. En el servidor configura `RUST_BINARIES_TAG=<tag>` y recrea los servicios:
   `docker compose up -d --build --force-recreate sunat-worker r2-archiver fiscal-public-api`.
4. Si un binario o su checksum no existe en la release, el build falla cerrado.

El servidor necesita salida HTTPS para descargar los assets de GitHub durante el
build de esas imágenes (no durante el runtime). Los assets de la release son
públicos por ser un repo público; el build no requiere token de GitHub.

## Caché de compilación (builds rápidos)

Los Dockerfiles restantes usan BuildKit y `--mount=type=cache` para reutilizar
descargas y compilaciones entre deploys:

- `app`: Playwright/Firefox y las dependencias de `automation/requirements.txt`
  se instalan en una capa que no depende del código; los wheels usan caché pip.
- `greenter-adapter`: Composer usa caché persistente.
- Frontend: `npm` usa caché persistente.

Para aprovecharla en el servidor:

1. Compila siempre con BuildKit (Docker Compose moderno lo usa por defecto;
   puedes forzarlo con `DOCKER_BUILDKIT=1`).
2. **No borres la caché de build** con `docker system prune -af` ni
   `docker builder prune -af` antes de desplegar. Si necesitas liberar disco,
   limpia solo imágenes colgantes: `docker image prune -f`.
3. Construye solo los servicios afectados (por ejemplo
   `docker compose build app greenter-adapter`) y luego recrea el stack con
   `docker compose up -d`. No uses `--no-cache` en deploys normales.
4. Si compilas desde otra máquina/CI y quieres compartir la caché con el
   servidor, usa `docker buildx` con `--cache-from type=registry` y
   `--cache-to type=registry,mode=max` hacia un registry privado.

## Redeploy sin dejar el worker parado

Un redeploy que solo recrea `app` puede dejar `sunat-worker` detenido hasta
reiniciarlo a mano. El worker no falla: queda sin arrancar.

Incluye siempre el worker en el redeploy, o recrea el stack completo:

```bash
docker compose up -d --build
# o, si solo tocas app/adapter:
docker compose up -d --build --force-recreate app greenter-adapter sunat-worker
```

`sunat-worker` declara `depends_on.app.restart: true`, por lo que Compose
también lo reinicia cuando `app` se recrea dentro de la misma operación.

## Onboarding fiscal automático

El onboarding fiscal automático (A.SPEC 0090) provisiona el usuario
secundario SUNAT con Playwright y luego importa el certificado del tenant. Para
que un despliegue quede operativo, revisa lo siguiente antes de exponer la
pantalla de bienvenida:

### Variables

- `LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC` (`1` = DNI por defecto; `4` carné
  de extranjería, `7` pasaporte).
- `LIBREFACT_ONBOARDING_SECONDARY_DNI` (obligatorio; el número de documento).
- `LIBREFACT_ONBOARDING_SECONDARY_NOMBRES` y
  `LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS` (obligatorios solo si el tipo de
  documento no es DNI).
- `LIBREFACT_ONBOARDING_SECONDARY_EMAIL` (opcional; si falta se usa el email del
  usuario autenticado que completa el onboarding).
- `LIBREFACT_ONBOARDING_SECONDARY_USER` (obligatorio; usuario SOL secundario de
  exactamente 8 caracteres).
- `LIBREFACT_ONBOARDING_SECONDARY_PASS` (obligatorio; clave de 8 a 12
  caracteres admitidos por SUNAT).
- `LIBREFACT_ONBOARDING_TIMEOUT_SECONDS` (timeout de la provisión; por defecto
  `300`, nginx cubre hasta 600s).
- `LIBREFACT_AUTOMATION_PYTHON` (intérprete que ejecuta `automation/`; si falta
  usa `automation/.venv/bin/python` y luego el Python de la app).

No guardes estos valores en el repositorio; configúralos en `.env` por
despliegue. El preflight nunca imprime sus valores.

### Red `egress`

El servicio `app` debe pertenecer a las redes `default` y `egress` de
`docker-compose.yml`. `default` es interna; `egress` es la que permite salir
por HTTPS hacia `e-menu.sunat.gob.pe` (SUNAT) y `cdt.reniec.gob.pe` (Reniec).
Sin `egress`, la provisión del usuario secundario falla por falta de
conectividad.

### Rebuild y migración

La imagen `app` instala Playwright con Firefox y copia el script de preflight.
Tras cambiar variables o código, recrea los contenedores afectados (incluido
`sunat-worker`):

```bash
docker compose up -d --build
# o, si solo cambias app/adaptador:
docker compose up -d --build --force-recreate app greenter-adapter sunat-worker
```

El entrypoint de `app` aplica las migraciones del core y de los plugins al
arrancar, incluida la migración `0010` de `configuracion` que crea
`cfg_fiscal_onboarding`. No hace falta ejecutarla a mano.

### Preflight de despliegue

El script `scripts/onboarding-deploy-check.py` es de solo lectura: no autentica
en SUNAT ni crea usuarios, requests o certificados. Verifica la configuración
de la identidad secundaria, que el intérprete de automatización importe
Playwright y tenga Firefox, que el adaptador responda, que la migración `0010`
esté aplicada y (salvo `--skip-network`) la salida HTTPS hacia SUNAT y Reniec.

```bash
docker compose exec app python /app/scripts/onboarding-deploy-check.py
# salida JSON o sin chequeo de red:
docker compose exec app python /app/scripts/onboarding-deploy-check.py --json
docker compose exec app python /app/scripts/onboarding-deploy-check.py --skip-network
```

Devuelve `0` solo si todos los checks pasan y `1` si alguno falla. `--timeout`
ajusta el timeout en segundos (por defecto 10). La salida no incluye
contraseñas, DNI ni URLs con credenciales.

### Prueba manual real de onboarding

Con el preflight en verde:

1. Usa un tenant sin certificado configurado (aparecerá la pantalla de
   bienvenida).
2. Entra con un usuario que tenga el permiso `configuracion.certificate.manage`.
3. Completa RUC, usuario SOL y contraseña SOL del tenant.
4. Espera a que termine la provisión y confirma que el certificado aparece en
   Configuración.

## Archivo de comprobantes en Cloudflare R2 (opcional)

El servicio Rust `r2-archiver` copia de forma asíncrona los artefactos
inmutables de emisiones y notas (PDF, XML firmado y XML del CDR extraído del
ZIP) a un bucket R2 usando una clave pública opaca de 128 bits por artefacto:

```text
d/{public_token}
```

La URL pública que ve el usuario es `https://<dominio>/d/<public_token>`, sin
tenant, RUC, serie, nombre de archivo ni extensión `.xml`/`.pdf`. La identidad
fiscal completa sigue en los metadatos del objeto y en la base de datos.

Está desactivado por defecto con `LIBREFACT_R2_ARCHIVE_ENABLED=false`. Con el
flag apagado la app no inserta filas en `fiscal_artifact_archives`, el modal de
emisión no muestra links y `r2-archiver` termina con código `0` registrando
`r2_archiver_disabled` sin exigir variables R2 ni hacer llamadas de red.

### Variables y activación

Además de `LIBREFACT_R2_ARCHIVE_ENABLED=true`, con el flag activo son
obligatorias:

- `LIBREFACT_R2_ENDPOINT` (endpoint S3 de la cuenta R2, HTTPS y sin path),
- `LIBREFACT_R2_BUCKET`,
- `LIBREFACT_R2_ACCESS_KEY_ID`,
- `LIBREFACT_R2_SECRET_ACCESS_KEY`,
- `LIBREFACT_R2_PUBLIC_BASE_URL` (URL HTTPS pública del bucket o dominio
  propio, sin `/` final; se usa para los links públicos `/d/{token}` del modal).

Opcionales: `LIBREFACT_R2_REGION` (`auto`),
`LIBREFACT_R2_CONCURRENCY` (`4`), `LIBREFACT_R2_POLL_INTERVAL_MS` (`1000`),
`LIBREFACT_R2_LEASE_SECONDS` (`60`), `LIBREFACT_R2_MAX_ATTEMPTS` (`8`),
`LIBREFACT_R2_HEALTH_BIND` (`127.0.0.1:9118` por defecto en el binario) y
`LIBREFACT_R2_CONTROL_URL` (`http://r2-archiver:9118` por defecto en Compose,
solo necesario si se sobrescribe la URL interna desde `app`). En Compose el
servicio escucha en `LIBREFACT_R2_HEALTH_BIND_DOCKER` (`0.0.0.0:9118`) para ser
accesible solo dentro de la red interna `default`; no se publica ningún puerto
del servicio al host. Si el binding se cambia en un contenedor debe ser
alcanzable desde la red interna de Compose.

El bucket puede configurarse como público mediante un dominio R2.dev o un
dominio propio en Cloudflare; la app no firma URLs ni gestiona acceso por
usuario a esos links. No expongas el endpoint S3 ni credenciales en el frontend.

### Permisos del token R2

Crea un token de API de Cloudflare R2 limitado al bucket configurado con
permiso **Object Read & Write** (`Object Read` y `Object Write` únicamente sobre
ese bucket). No uses credenciales de cuenta con permisos de administración ni
de otros buckets. Las credenciales solo se pasan al contenedor `r2-archiver` y
a la app solo se le pasa el flag y la URL pública para construir enlaces.

### Pestaña Configuración > Archivo R2

Con el plugin `configuracion` habilitado y la migración `0011` aplicada, los
usuarios con `configuracion.r2_archive.read` ven la pestaña **Archivo R2** en
Configuración con los conteos de la cola del tenant, la bandera R2 activa y los
últimos fallos saneados (sin rutas locales ni secretos). Quienes además tienen
`configuracion.r2_archive.manage` disponen de:

- **Probar conexión**: ejecuta un `HEAD` autenticado al bucket desde
  `r2-archiver` y muestra OK/latencia o el fallo saneado.
- **Sincronizar facturas legacy**: lanza un backfill idempotente acotado al
  tenant autenticado y muestra el progreso con resumen `scanned/queued/skipped`.
- **Sincronizar PDFs**: genera los PDFs faltantes de emisiones finalizadas del
  tenant actual (facturas/boletas aceptadas u observadas y rechazadas con
  evidencia) y los encola en R2; es idempotente y no duplica artefactos ya
  archivados con el mismo hash.
- **Reintentar fallidos**: devuelve a `PENDING` solo las filas `FAILED` del
  tenant actual.

La app Python actúa como proxy autenticado hacia `LIBREFACT_R2_CONTROL_URL`
(`http://r2-archiver:9118` en Compose). Las credenciales R2 siguen viviendo solo
en el contenedor `r2-archiver`. Con `LIBREFACT_R2_ARCHIVE_ENABLED=false` estas
acciones responden `409` sin hacer llamadas de red ni escrituras.

### Operación y backfill

1. Aplica las migraciones `0020` (outbox R2), `0021` (tokens públicos opacos)
   y `0011` de `configuracion` (permisos de la pestaña); el arranque de `app`
   las aplica automáticamente. `0021` reencola los objetos ya archivados para
   publicarlos bajo la nueva clave opaca.
2. Configura las variables R2 en `.env` y recrea `app` y `r2-archiver`:

   ```bash
   docker compose up -d --build --force-recreate app r2-archiver
   ```

3. Desde **Configuración > Archivo R2** puedes sincronizar los artefactos
   históricos del tenant actual. Para un backfill **global** (todos los tenants)
   por CLI —equivalente al modo histórico— usa:

   ```bash
   docker compose run --rm r2-archiver backfill
   ```

   Ambos modos son idempotentes: no duplican filas ni re-suben un objeto ya
   archivado con el mismo hash y nunca reenvían documentos a SUNAT. El estado
   del último backfill iniciado desde la UI vive en memoria del proceso
   `r2-archiver`: reiniciar el servicio lo devuelve a `IDLE`, pero las filas
   `PENDING` de `fiscal_artifact_archives` se conservan y el worker continúa
   procesándolas.

4. Verifica el estado y readiness:

   ```bash
   docker compose ps r2-archiver
   docker compose logs --tail=100 r2-archiver
   docker compose exec r2-archiver curl -fsS http://127.0.0.1:9118/ready
   ```

   Las filas `ARCHIVED` en `fiscal_artifact_archives` muestran `bucket`,
   `object_key`, `etag`, `archived_size` y `archived_at`; los errores quedan en
   `last_error_code`/`last_error_message`. Los logs son JSON estructurado sin
   credenciales, contenido de archivos ni URLs firmadas.

5. Prueba manual de despliegue con bucket real (no forma parte de la suite
   automática): emite una factura/boleta de prueba, espera a que la fila pase a
   `ARCHIVED`, descarga `PDF`, `XML firmado` y `CDR` desde los links públicos
   del modal y confirma que en R2 no existe ningún objeto `.zip`. Retira los
   objetos de prueba manualmente si lo necesitas; el archivador no implementa
   lifecycle ni borrado.

### Rollback

1. Apaga `LIBREFACT_R2_ARCHIVE_ENABLED=false` (o retira el servicio
   `r2-archiver` del compose) para detener nuevas subidas sin afectar la
   emisión SUNAT.
2. Para retirar la integración, drena/limpia filas activas (`PENDING`,
   `RUNNING`, `RETRY_WAIT`) de `fiscal_artifact_archives` y ejecuta el
   downgrade de la migración `0020`.
3. Los objetos ya subidos a R2 se conservan; su borrado requiere un
   procedimiento manual o una política de lifecycle en Cloudflare con el token
   R2. El archivado nunca reenvía documentos a SUNAT.

## Comandos útiles

```bash
docker compose logs -f app
docker compose logs -f sunat-worker
docker compose logs -f greenter-adapter
docker compose exec app bash
docker compose down          # conserva la base de datos
docker compose down -v       # borra también los volúmenes
```

El worker puede escalar de forma independiente (`docker compose up -d --scale
sunat-worker=2`) porque sincroniza leases en PostgreSQL. El adaptador conviene
mantenerlo en una sola réplica salvo que compartas su volumen de tokens.

## Consulta pública de comprobantes (`fiscal-public-api`)

Servicio Rust de solo lectura (`services/fiscal-public-api`) que sirve
`GET /api/v1/public/fiscal/search` para la página pública `/{ruc}`. No escribe
en PostgreSQL ni expone datos internos (tenant, rutas, claves R2).

### Variables

- `LIBREFACT_DATABASE_URL` (o fallback `DATABASE_URL`): obligatoria.
- `LIBREFACT_R2_PUBLIC_BASE_URL`: obligatoria, HTTPS, sin `/` final; los
  enlaces se construyen como `{base}/d/{public_token}`.
- `LIBREFACT_RECAPTCHA_SITE_KEY` y `LIBREFACT_RECAPTCHA_SECRET_KEY`:
  obligatorias. La página pública carga reCAPTCHA v3 con la site key y envía el
  token en `X-Recaptcha-Token`; el servicio Rust lo valida contra Google
  exigiendo `action=fiscal_lookup` y puntaje mínimo.
- `LIBREFACT_RECAPTCHA_MIN_SCORE`: opcional, por defecto `0.5` (rango `0.0` a
  `1.0`).
- `LIBREFACT_FISCAL_PUBLIC_BIND`: bind interno, por defecto `127.0.0.1:9119`
  (Compose lo fija en `0.0.0.0:9119`). El servicio falla cerrado si falta una
  variable obligatoria y los logs nunca imprimen credenciales.

### Operación

1. Aplica la migración `0022` (columnas desnormalizadas e índices de consulta
   pública); el arranque de `app` la aplica automáticamente.
2. Configura `LIBREFACT_R2_PUBLIC_BASE_URL` en `.env` y levanta el servicio:

   ```bash
   docker compose up -d --build fiscal-public-api app
   ```

3. Verifica readiness y logs (JSON, sin credenciales):

   ```bash
   docker compose ps fiscal-public-api
   docker compose logs --tail=100 fiscal-public-api
   docker compose exec fiscal-public-api curl -fsS http://127.0.0.1:9119/ready
   ```

4. nginx de `app` resuelve `fiscal-public-api` por DNS dinámico de Docker en
   `location ^~ /api/v1/public/fiscal/` con timeouts acotados (5s conexión,
   15s lectura/escritura) sin alterar las rutas `/api/` existentes. El servicio
   está en las redes `default` y `egress` (necesita salida HTTPS a Google para
   reCAPTCHA siteverify), sin puertos publicados, y la app no bloquea su
   arranque si falla.

### Rollback

1. Retirar `location ^~ /api/v1/public/fiscal/` de `docker/app/nginx.conf` y
   el servicio `fiscal-public-api` de `docker-compose.yml` detiene la
   exposición pública sin afectar la emisión SUNAT.
2. Ejecutar el downgrade de la migración `0022` elimina los índices y las
   columnas `issuer_ruc`/`total_amount`; no borra emisiones, notas ni
   artefactos archivados en R2.
3. Revertir el commit retira la ruta `/{ruc}`, el componente público y el
   servicio; los objetos R2 existentes se conservan.
