# A.SPEC 0066 — Recuperar seguimiento GRE con worker SUNAT en Rust

> `risk: high` — introduce una cola PostgreSQL, leases distribuidos, un binario Rust nuevo, migraciones y automatización fiscal multi-tenant.
>
> `owner: Lucas (solicitante)` — `approver: Lucas (solicitante)`.

## WHY

GRE se emite síncronamente y persiste ticket, estados y artefactos, pero su seguimiento depende de conciliación manual. Una caída después de obtener el ticket, o durante una consulta, deja la guía sin recuperación automática. Las notas de crédito y débito tienen conciliación no emisora, pero no ejecución durable.

El `event_outbox` del kernel no es una cola de trabajos: carece de leases, disponibilidad programada, deduplicación activa, recuperación de claims y `SKIP LOCKED`. No se autoriza Dramatiq, Redis u otro broker. PostgreSQL proporcionará persistencia y coordinación; Greenter seguirá siendo la única implementación de comunicación fiscal.

## WHAT

Entregar un corte vertical donde una GRE emitida síncronamente que obtiene ticket crea, en el mismo commit, un trabajo prioritario persistente; uno o más workers Rust asíncronos lo reclaman con lease, solicitan a SYSTUTOR la consulta idempotente mediante Greenter, reprograman el código `98` y fallos transitorios, y recuperan trabajos abandonados o GRE pendientes sin job. El mismo fundamento ejecuta conciliaciones seguras de notas de crédito/débito `UNKNOWN` sin reenviarlas.

Verdad falsable: **después de matar un worker con un trabajo GRE en curso, otro worker recupera el lease vencido y continúa consultando el mismo ticket, sin reemitir la guía, sin crear dos trabajos activos y sin cruzar tenants.**

## SCOPE

### 1. Cola fiscal PostgreSQL

- Crear un plugin de infraestructura de negocio `fiscal_queue`, separado del kernel, con migración y modelos `fiscal_jobs` y `fiscal_job_attempts`.
- Estados: `PENDING`, `RUNNING`, `RETRY_WAIT`, `COMPLETED`, `CANCELLED`, `DEAD`, `MANUAL_REVIEW`.
- Tipos: `GRE_TICKET_STATUS`, `CREDIT_NOTE_RECONCILIATION`, `DEBIT_NOTE_RECONCILIATION`.
- Persistir tenant, entorno, RUC, entidad, payload versionado, prioridad, intentos, disponibilidad, lease, error sanitizado, correlación y timestamps.
- Índice parcial único para impedir dos trabajos activos por `(tenant_id, job_type, entity_type, entity_id)`.
- Claim atómico por batch con `FOR UPDATE SKIP LOCKED`; ninguna llamada HTTP mantiene transacción o lock de fila abierto.
- Operaciones idempotentes de enqueue, claim, heartbeat, complete, retry, manual review, recuperación de leases e historial de intentos.

### 2. Executor interno SYSTUTOR

- Registrar rutas internas del plugin `fiscal_queue`, no rutas de usuario.
- `POST /internal/fiscal-jobs/{job_id}/execute` acepta identidad de instancia y token de servicio `LIBREFACT_FISCAL_WORKER_TOKEN`.
- Comparar el token en tiempo constante y fallar cerrado si no está configurado.
- Validar job `RUNNING`, instancia propietaria y lease vigente.
- Resolver `job_type` hacia servicios explícitos de GRE y ventas sin duplicar reglas fiscales ni interpretar CDR.
- Responder con outcomes `completed`, `retry`, `manual_review`, `cancelled`, más `reason_code` y `retry_after_seconds` cuando corresponda.
- Documento ya finalizado: `completed` sin otra llamada a SUNAT.

### 3. GRE prioritario y recuperable

- Mantener la emisión inicial GRE síncrona.
- Cuando `_apply_emit_result` obtiene `success=true` y ticket, insertar idempotentemente `GRE_TICKET_STATUS` antes del commit actual.
- No encolar seguimiento sin ticket.
- Reutilizar `documents.reconcile_document()` y `adapter_client.despatch_status()`; nunca llamar `emit_document()` desde jobs.
- Código `98`: `retry`, sin rechazo ni reenvío.
- Código `0`, aceptado con observaciones o `99`: `completed`, persistiendo artefactos.
- Timeout, conectividad y respuestas transitorias: `retry` con backoff.
- Inconsistencia de ticket, tenant, RUC, entorno o hash: `manual_review`, nunca rechazo automático.
- Sweeper idempotente para GRE con ticket y estado no final sin trabajo activo.
- GRE tiene prioridad mayor que las notas.

### 4. Conciliación de notas

- Al quedar una nota de crédito/débito con `tax_status=UNKNOWN`, insertar idempotentemente su job en la misma transacción.
- Reutilizar las funciones `reconcile` existentes.
- Ningún job de nota puede invocar `emit_document`.
- Estados finales completan; incertidumbre transitoria reprograma; identidad inconsistente pasa a revisión manual.

### 5. Worker Rust asíncrono

- Crear `services/sunat-worker/` como binario independiente.
- Usar `tokio`, `sqlx` PostgreSQL, `reqwest`, `serde`, `tracing`, `thiserror`, `uuid`, `chrono` y jitter mínimo. Sin ORM ni framework de jobs.
- Pool SQLx acotado, claim periódico por batch y concurrencia global con `tokio::sync::Semaphore`.
- Limitar por identidad `(tenant_id, issuer_ruc, environment)`; para varias réplicas usar advisory locks PostgreSQL sin sostener transacciones durante HTTP.
- Heartbeat de leases, reaper de leases vencidos y sweeper GRE periódico.
- Backoff exponencial con jitter; para `98`: 15 s, 30 s, 60 s, 2 min, 5 min, 10 min y tope configurable.
- Shutdown por señales: detener claims, esperar hasta el grace period y dejar recuperar el resto por lease.
- Logs estructurados con job, documento, tenant, correlación e instancia, sin secretos ni payload fiscal completo.
- Health/readiness livianos solo si son necesarios; Rust no expone API fiscal.

### 6. Pruebas de recuperación

- Migración, constraints e índices PostgreSQL reales.
- Dos claimers no obtienen el mismo job.
- Un lease vencido vuelve a ser reclamable.
- Enqueue repetido produce un solo job activo.
- Tenant A no ejecuta ni altera tenant B.
- GRE con ticket crea job en el mismo commit; rollback elimina ambos.
- Sweeper reconstruye job ausente sin duplicarlo.
- `98` reprograma; `0` y `99` completan.
- Repetir tras estado final no consulta otra vez.
- Tests Rust de backoff, outcomes, claim/recovery y shutdown determinista.

## OUT OF SCOPE

- Emisión inicial asíncrona de GRE.
- Emisión o reenvío automático de facturas, boletas o notas.
- Modificar `retry_emission()`; su riesgo queda en `docs/retry-emission-risk.md`.
- Automatizar conciliación de facturas/boletas.
- Reimplementar Greenter, UBL, firma, OAuth, CDR o reglas SUNAT.
- Modificar `vendor/systutor-core` o `event_outbox`.
- Dramatiq, Redis, Kafka, RabbitMQ, SQS u otro broker.
- Frontend o panel de jobs.
- Emisiones reales contra SUNAT producción durante verificación.
- Cambiar contratos públicos actuales de GRE, notas o artefactos.

## CONTRACT

Precondiciones:

- PostgreSQL disponible y migraciones de `gre`, `ventas` y `fiscal_queue` aplicadas.
- Greenter disponible para consultas; tests sin SUNAT producción.
- API y worker comparten `LIBREFACT_FISCAL_WORKER_TOKEN` no vacío.
- Worker recibe URL PostgreSQL compatible con SQLx y URL interna del API.

Postcondiciones:

1. Confirmar una GRE enviada con ticket deja exactamente un job activo `GRE_TICKET_STATUS`.
2. El claim entrega un job a una sola instancia y libera la transacción antes de HTTP.
3. Un `RUNNING` con lease vencido vuelve a estar disponible y conserva historial.
4. `98` programa otra consulta; `0`/`99` finalizan; incertidumbre no reenvía ni rechaza.
5. Repetir sobre documento final es no-op exitoso.
6. El sweeper repara GRE pendientes sin job y no duplica.
7. Notas `UNKNOWN` usan conciliación existente y nunca emisión.
8. Dos tenants progresan concurrentemente sin compartir jobs, leases o documentos.

## INVARIANTS

```yaml
invariants:
  - id: INV-01-gre-initial-sync
    statement: "La emisión inicial GRE continúa síncrona y conserva su contrato público."
    test: ".venv/bin/python -m pytest plugins/gre/tests/test_gre_api.py plugins/gre/tests/test_gre_emission.py plugins/gre/tests/test_gre31_emission.py -q"
  - id: INV-02-never-resend-gre
    statement: "El seguimiento GRE solo consulta tickets y no alcanza emit_document."
    test: ".venv/bin/python -m pytest plugins/gre/tests -q"
  - id: INV-03-never-resend-notes
    statement: "Los jobs de notas llaman reconcile y nunca emit_document."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_credit_note_reconcile_no_resend.py plugins/ventas/facturacion/tests/test_debit_note_reconcile_no_resend.py -q"
  - id: INV-04-greenter-authority
    statement: "Rust no implementa SUNAT, UBL, OAuth, firma o CDR."
    test: "cargo test --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-05-tenant-isolation
    statement: "Todo job, claim y ejecución está ligado al tenant."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests -q"
  - id: INV-06-no-extra-broker
    statement: "La cola usa únicamente PostgreSQL; no se añaden brokers."
    test: "cargo tree --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-07-no-kernel-change
    statement: "El kernel SYSTUTOR y event_outbox no se modifican."
    test: "git diff --exit-code -- vendor/systutor-core"
  - id: INV-08-no-production-emission
    statement: "La verificación no emite contra SUNAT producción."
    test: "Toda prueba live productiva está excluida de VERIFICATION."
  - id: INV-09-public-contracts
    statement: "Rutas y schemas públicos existentes permanecen compatibles."
    test: ".venv/bin/python -m pytest plugins/gre/tests/test_gre_api.py plugins/ventas/facturacion/tests/test_credit_note_api.py plugins/ventas/facturacion/tests/test_debit_note_api.py -q"
```

## VERIFICATION

Ejecutar desde la raíz:

```bash
cargo fmt --manifest-path services/sunat-worker/Cargo.toml -- --check
cargo clippy --manifest-path services/sunat-worker/Cargo.toml --all-targets -- -D warnings
cargo test --manifest-path services/sunat-worker/Cargo.toml
.venv/bin/python -m pytest plugins/fiscal_queue/tests -q
.venv/bin/python -m pytest plugins/gre/tests -q
.venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_credit_note_reconcile_no_resend.py plugins/ventas/facturacion/tests/test_debit_note_reconcile_no_resend.py plugins/ventas/facturacion/tests/test_credit_note_api.py plugins/ventas/facturacion/tests/test_debit_note_api.py -q
git diff --check
git diff --exit-code -- vendor/systutor-core services/greenter-adapter
```

Las pruebas PostgreSQL usarán schemas temporales y limpiarán sus datos. Si la base local no está disponible, se reporta `FAIL`, sin sustituirla silenciosamente por mocks.

## ROLLBACK

1. Detener `sunat-worker` para impedir nuevos claims.
2. Retirar el despliegue API de esta A.SPEC; emisión y conciliación manual existentes permanecen.
3. Ejecutar downgrade de `fiscal_queue` solo con sus tablas vacías. Debe fallar cerrado si hay historial; en ese caso exportar/auditar y aplicar migración compensatoria.
4. No revertir estados o artefactos ya conciliados: son hechos fiscales.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0066-rust-sunat-worker-gre-recovery.md
    - plugins/fiscal_queue/**
    - plugins/gre/backend/models.py
    - plugins/gre/backend/services/documents.py
    - plugins/gre/backend/plugin.py
    - plugins/gre/plugin.json
    - plugins/gre/tests/**
    - plugins/ventas/facturacion/backend/credit_notes/service.py
    - plugins/ventas/facturacion/backend/debit_notes/service.py
    - plugins/ventas/facturacion/tests/**
    - services/sunat-worker/**
    - docs/doc-rust-worker.md
  prohibited:
    - vendor/systutor-core/**
    - services/greenter-adapter/**
    - apps/web/**
    - plugins/ventas/facturacion/backend/services/emissions.py
    - docs/retry-emission-risk.md
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - PostgreSQL schema through fiscal_queue migration
    - GRE ticket scheduling and reconciliation
    - Credit/debit note UNKNOWN scheduling
    - New Rust worker deployment
  indirect:
    - PostgreSQL connection budget
    - Internal API request load
    - Greenter consultation rate
    - Multi-tenant fiscal operations
  must_not_affect:
    - Existing synchronous GRE emission and public contracts
    - Greenter adapter, UBL, signing, OAuth and CDR behavior
    - Manual GRE and note reconciliation endpoints
    - Invoice/boleta emission and retry_emission
    - SYSTUTOR kernel and event_outbox
    - Frontend applications
```

## Composition

```yaml
composition:
  requires_aspecs: [0058, 0059, 0065]
  must_compose_with:
    - Future A.SPEC for phases 4 and 5: invoices, receipts and production operation
  systemic_invariants:
    - PostgreSQL remains the only durable queue and coordination store
    - Greenter remains the sole SUNAT implementation
    - Fiscal uncertainty never authorizes automatic resend
  composition_checks:
    - cargo test --manifest-path services/sunat-worker/Cargo.toml
    - .venv/bin/python -m pytest plugins/fiscal_queue/tests plugins/gre/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/fiscal_queue/backend/models.py
    - plugins/fiscal_queue/backend/services/queue.py
    - plugins/fiscal_queue/backend/services/executor.py
    - plugins/fiscal_queue/backend/services/sweeper.py
    - services/sunat-worker/src/queue.rs
    - services/sunat-worker/src/runner.rs
    - services/sunat-worker/src/client.rs
```

## Traceability

- Requirement: `docs/doc-rust-worker.md`, A.SPEC 1 (fases 1–3), solicitada por Lucas el 2026-12-03.
- owner: Lucas (solicitante)
- approver: Lucas (solicitante)
- Commit: pendiente
- Deployment: binario `sunat-worker` independiente más plugin/migración `fiscal_queue`; producción requiere aprobación humana.

## Definition of Done

- [ ] Objective satisfied
- [ ] Scope respected
- [ ] Contract satisfied
- [ ] Independent falsable truth exists now
- [ ] Invariants preserved
- [ ] Verification passed
- [ ] Rollback / compensation is honest
- [ ] Composition checks passed when applicable
- [ ] No unrelated changes
- [ ] Structural constraints respected
- [ ] Traceability established
