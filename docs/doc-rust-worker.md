# Worker SUNAT en Rust

## 1. Objetivo

Construir un worker dedicado en Rust para administrar trabajos fiscales de SUNAT usando PostgreSQL como cola persistente, sin Dramatiq, Redis ni brokers adicionales.

La primera prioridad es que el seguimiento de GRE se recupere automáticamente de caídas del worker, del API, del adaptador o de la red. La emisión inicial de GRE continúa siendo síncrona; una vez obtenido el ticket, el seguimiento y la conciliación pasan al worker.

El worker no implementará reglas tributarias, generación UBL, firma, lectura de CDR ni protocolos SUNAT. Esas responsabilidades permanecen en SYSTUTOR y en el adaptador PHP basado en Greenter.

## 2. Decisiones arquitectónicas

- PostgreSQL será la única cola persistente.
- Se reutilizará el patrón transaccional del outbox, no la tabla `event_outbox` actual como cola de trabajos.
- Se creará una cola fiscal especializada, propuesta como `fiscal_jobs`.
- Rust se limitará a reclamar, coordinar, ejecutar y reprogramar trabajos.
- SYSTUTOR conservará las transiciones del dominio y la persistencia fiscal.
- Greenter seguirá siendo la única frontera para enviar y consultar SUNAT.
- La entrega será al menos una vez; la ejecución fiscal será idempotente.
- GRE tendrá prioridad operativa sobre otros trabajos fiscales.
- Un resultado ambiguo nunca se convertirá automáticamente en rechazo.
- La conciliación GRE consultará el ticket y nunca volverá a emitir la guía.

## 3. Arquitectura objetivo

```text
Cliente
   |
   v
SYSTUTOR API / plugins fiscales
   |
   | emisión inicial GRE síncrona
   v
Adaptador PHP / Greenter ----> SUNAT
   |
   | ticket y resultado inicial
   v
PostgreSQL
  - documentos fiscales
  - event_logs
  - fiscal_jobs
  - fiscal_job_attempts
   ^
   |
Worker Rust asíncrono
   |
   | API interna idempotente
   v
SYSTUTOR fiscal executor
   |
   v
Adaptador PHP / Greenter ----> consulta SUNAT
```

## 4. Responsabilidades

### 4.1 Worker Rust

- Reclamar trabajos mediante `FOR UPDATE SKIP LOCKED`.
- Ejecutar varios trabajos concurrentemente sin bloquear hilos.
- Aplicar límites globales y por identidad fiscal.
- Renovar leases de trabajos largos.
- Reprogramar consultas con backoff y jitter.
- Recuperar trabajos cuyo lease venció después de una caída.
- Registrar intentos, duración y resultado técnico.
- Mover trabajos agotados a revisión manual.
- Exponer health, readiness y métricas operativas.
- Cerrar ordenadamente: dejar de reclamar, terminar o liberar leases.

El worker no tendrá acceso a certificados, claves SOL ni tokens OAuth. Tampoco interpretará respuestas tributarias por su cuenta.

### 4.2 SYSTUTOR

- Crear el trabajo en la misma transacción que persiste el ticket GRE.
- Verificar tenant, RUC, entorno, entidad, ticket y estado esperado.
- Bloquear el documento antes de aplicar una transición.
- Hacer que cada operación interna sea idempotente.
- Invocar al adaptador existente.
- Persistir estados, CDR, hashes, artefactos y auditoría.
- Indicar al worker si debe completar, reintentar o enviar a revisión manual.

### 4.3 Adaptador PHP / Greenter

- Generar y firmar documentos.
- Realizar el envío inicial síncrono de GRE.
- Consultar tickets GRE.
- Administrar OAuth y el refresco controlado de tokens.
- Interpretar respuestas y CDR de SUNAT.
- Mantener separadas las operaciones de emisión y consulta.

## 5. Stack asíncrono de Rust

El binario se implementará sobre:

- `tokio`: runtime asíncrono, tareas, señales, intervalos y timeouts.
- `sqlx`: acceso asíncrono a PostgreSQL, pool y consultas verificables.
- `reqwest`: cliente HTTP asíncrono para la API interna de SYSTUTOR.
- `serde` y `serde_json`: contratos versionados y payloads JSON.
- `tracing` y `tracing-subscriber`: logs estructurados y correlación.
- `thiserror`: clasificación explícita de errores.
- `uuid`, `chrono` y `rand`: identidad, tiempos y jitter.
- `axum`, solo si se requiere un endpoint liviano para health/readiness y métricas; no será una API de dominio.

Se evitarán ORMs, frameworks de jobs y clientes SUNAT en Rust. El conjunto exacto de crates y sus features se fijará en la A.SPEC para no incorporar dependencias innecesarias.

## 6. Cola persistente

### 6.1 Tabla `fiscal_jobs`

Campos propuestos:

```text
id                    UUID PRIMARY KEY
tenant_id             UUID NOT NULL
environment           VARCHAR NOT NULL
issuer_ruc            VARCHAR(11) NOT NULL
job_type              VARCHAR NOT NULL
entity_type           VARCHAR NOT NULL
entity_id             UUID NOT NULL
deduplication_key     VARCHAR NOT NULL
payload_version       INTEGER NOT NULL
payload_json          JSONB NOT NULL
status                VARCHAR NOT NULL
priority              SMALLINT NOT NULL
attempt_count         INTEGER NOT NULL
max_attempts          INTEGER NOT NULL
available_at          TIMESTAMPTZ NOT NULL
locked_by             VARCHAR NULL
locked_at             TIMESTAMPTZ NULL
locked_until          TIMESTAMPTZ NULL
last_error_code       VARCHAR NULL
last_error_message    TEXT NULL
correlation_id        UUID NULL
event_log_id          UUID NULL
created_at            TIMESTAMPTZ NOT NULL
updated_at            TIMESTAMPTZ NOT NULL
completed_at          TIMESTAMPTZ NULL
```

Estados:

```text
PENDING
RUNNING
RETRY_WAIT
COMPLETED
CANCELLED
DEAD
MANUAL_REVIEW
```

Tipos iniciales:

```text
GRE_TICKET_STATUS
CREDIT_NOTE_RECONCILIATION
DEBIT_NOTE_RECONCILIATION
```

La emisión asíncrona de documentos no forma parte del primer corte.

### 6.2 Historial `fiscal_job_attempts`

Cada ejecución registrará como mínimo:

- Trabajo e intento.
- Instancia del worker.
- Inicio y fin.
- Resultado técnico sanitizado.
- Código de error.
- Próxima fecha programada.
- Correlation ID.

No se guardarán secretos, certificados, tokens ni payloads fiscales completos.

### 6.3 Deduplicación

Solo podrá existir un trabajo activo por operación y entidad:

```text
tenant_id + job_type + entity_type + entity_id
```

La clave de deduplicación incluirá además entorno, RUC y versión del payload. El payload contendrá referencias y precondiciones, no credenciales:

```json
{
  "document_id": "uuid",
  "expected_ticket": "ticket-sunat",
  "expected_tax_status": "PENDING",
  "expected_payload_hash": "sha256"
}
```

## 7. Claim, lease y recuperación

El claim será una transacción corta basada en:

```sql
SELECT id
FROM fiscal_jobs
WHERE status IN ('PENDING', 'RETRY_WAIT')
  AND available_at <= now()
  AND (locked_until IS NULL OR locked_until < now())
ORDER BY priority DESC, available_at, created_at
FOR UPDATE SKIP LOCKED
LIMIT $1;
```

Los trabajos reclamados pasan a `RUNNING` con `locked_by`, `locked_at` y `locked_until`. La consulta remota se realiza después de confirmar el claim, sin mantener locks ni transacciones abiertas durante la llamada HTTP.

Un supervisor asíncrono renovará el lease mientras el trabajo siga activo. Un reaper periódico devolverá a `RETRY_WAIT` todo trabajo `RUNNING` cuyo lease haya vencido. Esto permite recuperar automáticamente:

- Caídas abruptas del worker.
- Reinicios de contenedores o de la máquina.
- Pérdida temporal de red.
- Timeouts de SYSTUTOR, Greenter o SUNAT.
- Trabajos reclamados y no finalizados.

Además, un sweeper detectará GRE con ticket y estado no final que no tengan un trabajo activo, y reconstruirá idempotentemente el trabajo faltante.

## 8. Prioridad y concurrencia multi-tenant

`GRE_TICKET_STATUS` tendrá la prioridad más alta de la cola durante el primer corte. La selección evitará que un tenant monopolice todos los slots.

La identidad de control de concurrencia será:

```text
tenant_id + issuer_ruc + environment
```

Se aplicarán:

- Un semáforo global asíncrono con `tokio::sync::Semaphore`.
- Un límite local por identidad fiscal.
- Coordinación entre réplicas mediante advisory locks de PostgreSQL cuando sea necesario limitar llamadas simultáneas para la misma identidad.
- Tamaño de batch y concurrencia configurables.
- Pool `sqlx` acotado, independiente del pool del API.

La tarea principal no esperará secuencialmente cada llamada: lanzará tareas asíncronas supervisadas y conservará control de cancelación, lease y shutdown.

## 9. Flujo GRE prioritario

### 9.1 Emisión síncrona

La emisión inicial se mantiene en el flujo existente:

```text
API -> plugin GRE -> adaptador PHP/Greenter -> SUNAT
```

Cuando SUNAT devuelve un ticket, la misma transacción que persiste el documento debe guardar:

```text
transport_status = SENT
tax_status = PENDING
ticket = <ticket SUNAT>
fiscal_job = GRE_TICKET_STATUS / PENDING
```

### 9.2 Seguimiento asíncrono

1. Rust reclama el trabajo.
2. Rust invoca el executor interno usando `job_id` y su identidad de instancia.
3. SYSTUTOR bloquea y valida el trabajo y el documento.
4. SYSTUTOR llama a `adapter_client.despatch_status()`.
5. El adaptador ejecuta `GreDespatchStatus`.
6. Greenter consulta el ticket y procesa el resultado.
7. SYSTUTOR persiste la transición y devuelve una decisión al worker.

Resultados:

- Código `98`: reprogramar; SUNAT aún procesa el ticket.
- Código `0`: aceptar y completar el trabajo.
- Código `0` con observaciones: aceptar con observaciones y completar.
- Código `99`: rechazar y completar.
- Timeout o fallo transitorio: reintentar.
- Estado desconocido persistente: `MANUAL_REVIEW`.
- Documento ya finalizado: completar idempotentemente sin consultar SUNAT.

La ruta de seguimiento no tendrá acceso a la operación de emisión.

## 10. Reintentos

### 10.1 Ticket en procesamiento

El código `98` no contará como error técnico. Una secuencia inicial posible es:

```text
15 s, 30 s, 60 s, 2 min, 5 min, 10 min
```

Después se usará una frecuencia menor hasta alcanzar la ventana máxima definida por configuración.

### 10.2 Fallos transitorios

Timeouts, errores de conexión, HTTP `429`, `502`, `503` y `504`, o bloqueos temporales de autenticación usarán backoff exponencial con jitter y un tope.

### 10.3 Fallos no reintentables

Inconsistencias de tenant, RUC, entorno, ticket, hash o entidad pasarán a `MANUAL_REVIEW`. Agotar intentos nunca convertirá un estado incierto en `REJECTED`.

## 11. API interna idempotente

Frontera propuesta:

```text
POST /internal/fiscal-jobs/{job_id}/execute
```

La API se autenticará como servicio interno. El endpoint verificará el lease, la instancia, el tenant y las precondiciones del documento antes de ejecutar.

Respuesta sugerida:

```json
{
  "outcome": "retry",
  "retry_after_seconds": 60,
  "reason_code": "SUNAT_PROCESSING"
}
```

Outcomes permitidos:

```text
completed
retry
manual_review
cancelled
```

Si el worker cae después de que SYSTUTOR aplicó el resultado pero antes de completar el job, la siguiente ejecución detectará el estado final y responderá `completed` sin repetir la consulta.

## 12. Observabilidad y operación

Métricas mínimas:

- Trabajos pendientes por tipo, tenant y entorno.
- Edad del trabajo pendiente más antiguo.
- Trabajos activos y leases vencidos.
- Intentos y latencia por outcome.
- Consultas GRE con códigos `98`, `0`, `99` y desconocidos.
- Trabajos en `MANUAL_REVIEW` o `DEAD`.
- Recuperaciones realizadas por reaper y sweeper.

Los logs usarán `job_id`, `document_id`, `tenant_id`, `correlation_id` e `instance_id`, sin incluir secretos ni contenido fiscal sensible.

Readiness comprobará PostgreSQL y la capacidad de reclamar trabajos. La caída temporal del adaptador no debe apagar el proceso: debe reflejarse como reintentos y en métricas.

## 13. Organización por A.SPEC

### A.SPEC 1 — Fundamento, GRE y conciliación de notas

Agrupa las fases 1, 2 y 3:

1. Cola PostgreSQL, leases, intentos, executor interno y autenticación.
2. Worker Rust asíncrono con Tokio, SQLx, recuperación y observabilidad base.
3. Seguimiento prioritario de tickets GRE manteniendo emisión síncrona.
4. Sweeper de GRE pendientes sin trabajo activo.
5. Conciliación de notas de crédito y débito en estado incierto.
6. Pruebas de concurrencia multi-tenant, duplicados, caída y recuperación.

Esta A.SPEC debe entregar primero un corte vertical GRE recuperable antes de habilitar la conciliación de notas.

### A.SPEC 2 — Documentos generales y operación productiva

Agrupa las fases 4 y 5:

1. Conciliación segura de facturas y boletas.
2. Integración con otros mecanismos SUNAT que tengan tickets.
3. Endurecimiento de despliegue, métricas, alertas y runbooks.
4. Escalado horizontal y límites operativos por identidad fiscal.
5. Retención, archivado y atención de `MANUAL_REVIEW`/`DEAD`.
6. Pruebas de caos y recuperación en producción controlada.

La automatización de facturas y boletas queda condicionada a resolver primero la advertencia registrada en `docs/retry-emission-risk.md`.

## 14. Criterios arquitectónicos de aceptación

- Reiniciar el worker no pierde trabajos GRE.
- Dos o más workers no procesan simultáneamente el mismo job.
- Un lease vencido permite recuperar un trabajo abandonado.
- Una repetición después de una caída no duplica transiciones fiscales.
- Una GRE con ticket y estado pendiente recupera su seguimiento aunque falte el job original.
- El código `98` se reprograma sin considerarse rechazo ni fallo definitivo.
- El seguimiento GRE no puede ejecutar la ruta de emisión.
- No se añaden Dramatiq, Redis ni brokers.
- Rust usa I/O asíncrono con Tokio, SQLx y un cliente HTTP asíncrono.
- Greenter continúa siendo la única implementación de comunicación SUNAT.

## 15. Implementación A.SPEC 0066

La primera entrega quedó materializada así:

- `plugins/fiscal_queue/`: migración `fiscal_jobs`/`fiscal_job_attempts`, índice
  parcial único de trabajo activo, claim `FOR UPDATE SKIP LOCKED`, heartbeat,
  recuperación de leases, executor interno y sweeper GRE.
- `services/sunat-worker/`: binario Tokio + SQLx + reqwest con concurrencia
  global, límite por identidad, advisory locks PostgreSQL, heartbeat, reaper,
  sweeper, backoff y shutdown por señales.
- `plugins/gre/backend/services/documents.py`: al obtener ticket, el job
  `GRE_TICKET_STATUS` se inserta en la misma transacción del documento.
- `plugins/ventas/facturacion/backend/{credit_notes,debit_notes}/service.py`:
  una nota `UNKNOWN` inserta su job de conciliación en la misma transacción.

Rutas internas reales, montadas por el runtime de plugins:

```text
POST /api/v1/plugins/fiscal_queue/internal/fiscal-jobs/{job_id}/execute
POST /api/v1/plugins/fiscal_queue/internal/fiscal-jobs/sweep
```

Ambas exigen `X-Fiscal-Worker-Token` (`LIBREFACT_FISCAL_WORKER_TOKEN`). La
primera exige además `X-Fiscal-Worker-Instance`; si el token no está
configurado responde `503` y no ejecuta nada.

El worker usa `LIBREFACT_FISCAL_API_URL` para apuntar a esa base, por ejemplo
`http://api:8000/api/v1/plugins/fiscal_queue`. Las variables operativas están
documentadas en `services/sunat-worker/README.md`.

