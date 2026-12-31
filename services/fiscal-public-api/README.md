# fiscal-public-api

Servicio Rust async-first de solo lectura para la consulta pública de
comprobantes fiscales por RUC (`GET /api/v1/public/fiscal/search`). Se conecta
a PostgreSQL (`LIBREFACT_DATABASE_URL` o `DATABASE_URL`) y construye enlaces
públicos opacos `{LIBREFACT_R2_PUBLIC_BASE_URL}/d/{public_token}` solo para
artefactos `ARCHIVED`.

## Endpoints

- `GET /live`: liveness (`200`).
- `GET /ready`: `SELECT 1` contra PostgreSQL (`200`/`503`).
- `GET /api/v1/public/fiscal/config`: devuelve `{recaptcha_site_key}` para que
  el frontend cargue reCAPTCHA v3.
- `GET /api/v1/public/fiscal/search?ruc=&tipo=&serie=&numero=&total=`:
  búsqueda exacta en ambiente `PRODUCTION`, estado aceptado y PDF `ARCHIVED`.
  Requiere header `X-Recaptcha-Token` válido (reCAPTCHA v3, action
  `fiscal_lookup`, score >= `LIBREFACT_RECAPTCHA_MIN_SCORE`). Responde `200`
  con PDF/XML/CDR opcionales, `400 INVALID_QUERY`/`RECAPTCHA_REQUIRED`,
  `403 RECAPTCHA_FAILED`, `404 DOCUMENT_NOT_FOUND`,
  `503 RECAPTCHA_UNAVAILABLE`/`SERVICE_UNAVAILABLE`, siempre con
  `Cache-Control: no-store`.

## Configuración

- `LIBREFACT_DATABASE_URL` (fallback `DATABASE_URL`), obligatoria.
- `LIBREFACT_R2_PUBLIC_BASE_URL`, obligatoria, HTTPS sin `/` final.
- `LIBREFACT_RECAPTCHA_SITE_KEY`, obligatoria.
- `LIBREFACT_RECAPTCHA_SECRET_KEY`, obligatoria.
- `LIBREFACT_RECAPTCHA_MIN_SCORE`, opcional (`0.5` por defecto, rango 0..1).
- `LIBREFACT_FISCAL_PUBLIC_BIND`, por defecto `127.0.0.1:9119`.

Fail-closed si falta una variable obligatoria. Los logs son JSON y no exponen
la URL de base ni credenciales.

## Pruebas

```bash
cargo test --manifest-path services/fiscal-public-api/Cargo.toml --locked
cargo build --release --manifest-path services/fiscal-public-api/Cargo.toml --locked
```
