# sunat-worker

Binario Rust asíncrono que reclama trabajos fiscales desde PostgreSQL y llama al
executor interno de SYSTUTOR. No implementa SUNAT, UBL, firma, OAuth ni CDR:
Greenter sigue siendo la única frontera fiscal.

## Flujo

1. Reclama un batch con `FOR UPDATE SKIP LOCKED`, incrementa el intento y toma
   un lease.
2. Limita la concurrencia global con `tokio::sync::Semaphore` y por identidad
   `(tenant_id, issuer_ruc, environment)` con un semáforo local y un advisory
   lock PostgreSQL entre réplicas.
3. Renueva el lease con heartbeat mientras ejecuta.
4. Llama `POST {LIBREFACT_FISCAL_API_URL}/internal/fiscal-jobs/{id}/execute`
   con `X-Fiscal-Worker-Token` y `X-Fiscal-Worker-Instance`.
5. Aplica el outcome: `completed`, `retry`, `manual_review` o `cancelled`.
6. Un reaper devuelve a `RETRY_WAIT` los leases vencidos. Un sweeper llama al
   endpoint interno para reconstruir jobs GRE faltantes.

El executor no mantiene transacciones ni locks de fila durante HTTP. Una caída
del worker deja el lease; otro worker lo recupera y consulta el mismo ticket sin
reemitir.

## Variables

| Variable | Default | Uso |
| --- | --- | --- |
| `LIBREFACT_DATABASE_URL` | requerida | URL PostgreSQL (acepta esquema `postgresql+psycopg://`) |
| `LIBREFACT_FISCAL_API_URL` | `http://127.0.0.1:8000/api/v1/plugins/fiscal_queue` | Base de rutas internas |
| `LIBREFACT_FISCAL_WORKER_TOKEN` | requerida | Token de servicio compartido con el API; falla cerrado |
| `LIBREFACT_FISCAL_WORKER_INSTANCE` | host-pid-uuid | Identidad del worker |
| `LIBREFACT_FISCAL_WORKER_CONCURRENCY` | `8` | Concurrencia global |
| `LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY` | `1` | Límite local por identidad fiscal |
| `LIBREFACT_FISCAL_WORKER_BATCH_SIZE` | `4` | Tamaño de claim |
| `LIBREFACT_FISCAL_WORKER_LEASE_SECONDS` | `60` | Duración del lease |
| `LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS` | `20` | Renovación del lease |
| `LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS` | `1000` | Pausa sin trabajos |
| `LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS` | `30` | Reaper de leases |
| `LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS` | `60` | Sweeper GRE |
| `LIBREFACT_FISCAL_WORKER_SHUTDOWN_GRACE_SECONDS` | `30` | Espera de tareas en curso |
| `LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS` | `600` | Tope de backoff |
| `LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS` | `30` | Timeout del executor |
| `LIBREFACT_FISCAL_WORKER_POOL_SIZE` | `16` | Pool SQLx acotado |

## Backoff

- Código `98`: `15 s, 30 s, 60 s, 2 min, 5 min, 10 min`, luego el tope
  configurado. No es rechazo ni reenvío.
- Fallos transitorios: exponencial desde 5 s con jitter simétrico y tope.
- Agotar intentos mueve el job a `MANUAL_REVIEW`; nunca a `REJECTED`.

## Operación

```bash
cargo run --release --manifest-path services/sunat-worker/Cargo.toml
```

Señales `SIGINT`/`SIGTERM` detienen nuevos claims, esperan el grace period y
dejan el resto de leases para recuperación. Los logs son JSON estructurado con
`job_id`, `document_id`, `tenant_id`, `correlation_id` e `instance_id`; no
incluyen secretos ni payload fiscal completo.
