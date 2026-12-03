# Cola Fiscal

Plugin de infraestructura de negocio para trabajos fiscales durables sobre
PostgreSQL. No es parte del kernel SYSTUTOR y no implementa reglas SUNAT,
UBL, firma, OAuth ni CDR; esas responsabilidades siguen en Greenter y en los
plugins fiscales de dominio.

## Modelo

- `fiscal_jobs`: trabajo durable con tenant, entorno, RUC, entidad, payload
  versionado, prioridad, intentos, disponibilidad, lease, error sanitizado y
  correlación.
- `fiscal_job_attempts`: historial técnico por claim, sin secretos ni payload
  fiscal completo.

Estados: `PENDING`, `RUNNING`, `RETRY_WAIT`, `COMPLETED`, `CANCELLED`, `DEAD`,
`MANUAL_REVIEW`.

Tipos: `GRE_TICKET_STATUS`, `CREDIT_NOTE_RECONCILIATION`,
`DEBIT_NOTE_RECONCILIATION`.

## Garantías

- Solo un trabajo activo por `(tenant_id, job_type, entity_type, entity_id)`
  mediante índice parcial único.
- Claim atómico con `FOR UPDATE SKIP LOCKED`; el executor nunca mantiene una
  transacción o lock de fila durante una llamada HTTP.
- Los jobs GRE tienen prioridad operativa sobre las notas.
- La reconciliación de notas reutiliza los servicios existentes y nunca emite.
- El worker Rust reclama, renueva leases, recupera leases vencidos y ejecuta el
  endpoint interno; PostgreSQL es la única cola.

## API interna

Rutas montadas por el runtime de plugins bajo
`/api/v1/plugins/fiscal_queue/internal`:

- `POST /fiscal-jobs/{job_id}/execute`
- `POST /fiscal-jobs/sweep`

Ambas requieren `X-Fiscal-Worker-Token` igual a
`LIBREFACT_FISCAL_WORKER_TOKEN` y fallan cerrado si la variable no está
configurada. `execute` también requiere `X-Fiscal-Worker-Instance` y valida que
el job esté `RUNNING`, sea propiedad de esa instancia y tenga lease vigente.

## Migración

`migrations/0001_create_fiscal_jobs.py`. El downgrade falla cerrado si existe
historial en `fiscal_jobs` o `fiscal_job_attempts`.

## Operación

El binario `services/sunat-worker` reclama trabajos, llama al executor y
actualiza el resultado en PostgreSQL. Una caída del worker deja el lease para
que otro worker lo recupere; la consulta SUNAT es idempotente por ticket.
