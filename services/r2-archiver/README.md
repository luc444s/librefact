# r2-archiver

Servicio Rust que archiva de forma asíncrona los artefactos fiscales locales
(PDF, XML firmado y XML del CDR) en Cloudflare R2, usando un bucket único y una
clave pública opaca por artefacto (`d/{token}`) para no exponer tenant, RUC,
documento ni extensión en la URL. Es una capacidad nueva en Rust; el backend
Python solo registra filas de outbox y genera el PDF local mínimo.

## Arquitectura

- `config`: lee `LIBREFACT_R2_ARCHIVE_ENABLED` y valida configuración. Un valor
  inválido o credenciales faltantes con el flag activo fallan cerrado al
  arrancar, sin imprimir valores secretos. Con el flag apagado no exige
  variables R2 ni base de datos, registra `r2_archiver_disabled` y sale con
  código `0`.
- `queue`: reclama filas `PENDING`/`RETRY_WAIT` con `FOR UPDATE SKIP LOCKED`,
  incrementa intentos, toma lease renovable, persiste `ARCHIVED`/`RETRY_WAIT`/
  `FAILED` y recupera leases vencidos.
- `key`: valida el token público de 32 hex (128 bits) de la fila de outbox y
  construye la clave opaca `d/{token}`; la identidad fiscal completa
  (`slug`, entorno, RUC, tipo, serie, número) queda en los metadatos del objeto.
  La URL pública es `{LIBREFACT_R2_PUBLIC_BASE_URL}/d/{token}`, sin extensión
  ni nombre de archivo.

- `storage`: resuelve rutas dentro de `storage/sunat/` sin traversal, verifica
  SHA-256 y tamaño contra la fila, valida cabecera `%PDF-` para PDF y XML básico
  para XML/CDR.
- `cdr`: lee el ZIP local y extrae el XML del CDR (preferencia `R-*.xml`, si no
  el único `.xml`), preservando los bytes originales. Nunca sube ni genera
  objetos `.zip`.
- `s3`: cliente S3 compatible con SigV4 (`HEAD`/`PUT` path-style) con TLS,
  metadatos `tenant-id`, `tenant-slug`, `issuer-ruc`, `document-type`, `series`,
  `number`, `artifact-kind`, `source-sha256` y `content-type` correcto.
- `pipeline`: si el objeto ya existe con el mismo hash/tamaño no lo vuelve a
  subir; valida hash local antes de sobrescribir. Errores de validación son
  permanentes (`FAILED`); errores de red/5xx/429/timeout son transitorios con
  backoff exponencial y jitter hasta `max_attempts`.
- `backfill`: escanea emisiones y notas existentes, calcula hash/tamaño local y
  crea/actualiza filas de outbox de forma idempotente. Con el flag apagado sale
  sin escribir.
- `worker`: concurrencia acotada, heartbeat de lease, apagado ordenado por
  `SIGINT`/`SIGTERM`, logs JSON estructurados (`archive_id`, `tenant_id`,
  `issuer_ruc`, `artifact_kind`, `object_key`, `status`) sin credenciales ni
  contenido.
- `health`: `GET /ready` en `LIBREFACT_R2_HEALTH_BIND` (default
  `127.0.0.1:9118`) valida conexión a la base; no llama a R2 por request.

## Variables

| Variable | Default | Uso |
| --- | --- | --- |
| `LIBREFACT_R2_ARCHIVE_ENABLED` | `false` | Flag global `1/true/yes/on` o `0/false/no/off` |
| `LIBREFACT_DATABASE_URL` | requerida con flag activo | PostgreSQL (`postgresql+psycopg://` aceptado) |
| `LIBREFACT_R2_ENDPOINT` | requerida con flag activo | Endpoint S3 HTTPS de R2, sin path |
| `LIBREFACT_R2_BUCKET` | requerida con flag activo | Bucket único |
| `LIBREFACT_R2_ACCESS_KEY_ID` | requerida con flag activo | Access key del token limitado al bucket |
| `LIBREFACT_R2_SECRET_ACCESS_KEY` | requerida con flag activo | Secret del token (nunca se loguea) |
| `LIBREFACT_R2_PUBLIC_BASE_URL` | requerida con flag activo | URL HTTPS pública del bucket/dominio propio para los links opacos `/d/{token}` |
| `LIBREFACT_R2_REGION` | `auto` | Región SigV4 |
| `LIBREFACT_R2_CONCURRENCY` | `4` | Concurrencia de archivado |
| `LIBREFACT_R2_POLL_INTERVAL_MS` | `1000` | Pausa sin trabajo |
| `LIBREFACT_R2_LEASE_SECONDS` | `60` | Duración del lease |
| `LIBREFACT_R2_MAX_ATTEMPTS` | `8` | Intentos máximos antes de `FAILED` |
| `LIBREFACT_R2_HEALTH_BIND` | `127.0.0.1:9118` | Bind local del healthcheck |
| `LIBREFACT_R2_STORAGE_ROOT` | `.` | Raíz donde vive `storage/sunat/` (opcional) |

## Comandos

```bash
# Worker (modo por defecto)
cargo run --release --manifest-path services/r2-archiver/Cargo.toml

# Backfill idempotente de artefactos históricos
cargo run --release --manifest-path services/r2-archiver/Cargo.toml -- backfill

# Tests (usan PostgreSQL local y un fake store; no llaman a Cloudflare)
cargo test --manifest-path services/r2-archiver/Cargo.toml --locked

# Build release
cargo build --release --manifest-path services/r2-archiver/Cargo.toml --locked
```

Los tests de integración usan `LIBREFACT_TEST_DATABASE_URL`,
`LIBREFACT_DATABASE_URL` o `DATABASE_URL` (por defecto
`postgres://postgres:postgres@localhost:5432/librefact`) para crear un schema
temporal y lo eliminan al terminar. La prueba manual con un bucket R2 real es
un paso de despliegue documentado en `docker/README.md`.
