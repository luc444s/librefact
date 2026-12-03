# A.SPEC 0067 — Conciliar comprobantes y operar la cola fiscal en producción

> `risk: high` — automatiza consultas fiscales de facturas y boletas, amplía la
> cola distribuida, expone operación administrativa y define retención. Un error
> puede cruzar tenants, perder evidencia o provocar una duplicación fiscal.

## WHY

La A.SPEC 0066 entregó la cola PostgreSQL y el worker Rust para seguimiento GRE
y conciliación de notas. La A.SPEC 0066.5 impidió que un resultado ambiguo
active un segundo envío: eliminó el fallback HTTP → CLI, separó fallos previos
al transporte de fallos ambiguos y prohibió retry de `UNKNOWN`.

Las facturas y boletas `UNKNOWN` todavía requieren intervención manual y pueden
quedar olvidadas. Además, la cola carece del cierre operacional necesario para
producción: health/readiness/métricas consumibles, alertas y runbooks, atención
auditada de `MANUAL_REVIEW`/`DEAD`, retención, validación multi-réplica y pruebas
de caída controlada.

## WHAT

Entregar el segundo corte completo del worker SUNAT: toda factura o boleta que
queda `UNKNOWN` crea durablemente un trabajo de conciliación no emisora; el
worker consulta SUNAT por la identidad fiscal original mediante SYSTUTOR y
Greenter, recupera estados y artefactos concluyentes, conserva la incertidumbre
cuando SUNAT no aporta evidencia y deriva los casos agotados a revisión humana.
El mismo corte deja la cola operable en producción con métricas, límites
multi-réplica, atención auditada, retención y runbooks verificables.

Verdad falsable: **después de perder la respuesta de una factura o boleta, dos
réplicas del worker pueden recuperar y conciliar el comprobante por su identidad
original sin volver a emitirlo, sin crear dos jobs activos, sin cruzar tenants y
sin perder el caso aunque una réplica caiga; si SUNAT no da una respuesta
concluyente, el documento permanece `UNKNOWN` y termina en revisión humana.**

## SCOPE

### 1. Conciliación durable de facturas y boletas

- Añadir tipos `INVOICE_RECONCILIATION` y `RECEIPT_RECONCILIATION` a la cola y
  su migración compatible con instalaciones existentes.
- Cuando una emisión de `FACTURA` o `BOLETA` termina en `UNKNOWN`, insertar su
  job idempotente antes del mismo commit de la petición. Un rollback elimina
  tanto la transición como el job.
- El payload del job contiene referencias y precondiciones: `emission_id`, tipo
  de documento, serie, número, RUC, entorno y hash del request persistido; nunca
  credenciales ni contenido fiscal completo.
- El sweeper crea el job faltante para emisiones `UNKNOWN` sin trabajo activo.
- El executor bloquea y vuelve a validar tenant, RUC, entorno, tipo, identidad y
  hash antes de consultar.
- Reutilizar `adapter_client.reconcile_document()` y el endpoint no emisor
  `/documents/status`; un job no puede llamar `emit_document()` ni
  `retry_emission()`.
- Respuesta concluyente aceptada o rechazada: persistir transición, CDR,
  observaciones y artefactos disponibles, y completar el job.
- Documento no encontrado, timeout, conectividad, `429`, `5xx`, respuesta
  inválida o resultado no concluyente: mantener `UNKNOWN` y reprogramar con
  backoff; agotar la política termina en `MANUAL_REVIEW`, nunca en `REJECTED`.
- Emisión ya final: completar idempotentemente sin consultar otra vez.
- Una acción humana nunca puede convertir `UNKNOWN` en `ERROR` ni ejecutar un
  reenvío. La emisión de un documento nuevo queda fuera de esta operación.

### 2. Mecanismos SUNAT con ticket

- Inventariar en `docs/sunat-worker-operations.md` los mecanismos fiscales
  presentes en el repositorio y declarar para cada uno su identidad de consulta,
  tipo de job y si dispone de ticket.
- GRE continúa usando `GRE_TICKET_STATUS`; facturas, boletas y notas consultan
  por identidad y no se presentan falsamente como mecanismos con ticket.
- No introducir un job genérico que acepte rutas, métodos o nombres de función
  desde `payload_json`. Cada mecanismo soportado debe tener dispatch explícito.
- En este repositorio GRE es el único mecanismo con ticket actualmente
  implementado; cualquier mecanismo futuro queda `UNSUPPORTED` hasta contar con
  tipo de job, executor e invariantes no emisoras explícitas.

### 3. Health, readiness, métricas y alertas

- Exponer en el proceso Rust endpoints separados de liveness, readiness y
  métricas. No son una API fiscal ni aceptan comandos de dominio.
- Liveness prueba que el proceso/event loop responde. Readiness exige conexión
  PostgreSQL y capacidad de ejecutar una consulta de cola sin reclamar jobs; la
  indisponibilidad temporal del adaptador no mata el proceso.
- Métricas mínimas, sin RUC completo ni payload fiscal como labels:
  - jobs por tipo, estado y entorno;
  - edad del job disponible más antiguo;
  - jobs en ejecución y leases vencidos;
  - intentos, outcomes y latencia;
  - reaper/sweeper y conciliaciones concluyentes/no concluyentes;
  - `MANUAL_REVIEW` y `DEAD`;
  - saturación global, por identidad y del pool SQLx.
- Definir umbrales y alertas accionables en el runbook para backlog antiguo,
  leases vencidos, errores sostenidos, jobs manuales/dead y readiness caída.
- Logs estructurados conservan IDs técnicos y correlación, sin secretos,
  certificados, tokens, XML/CDR ni payloads fiscales completos.

### 4. Escalado horizontal y límites operativos

- Conservar semáforo global por réplica y coordinación PostgreSQL entre réplicas
  por `(tenant_id, issuer_ruc, environment)` sin mantener transacciones durante
  HTTP.
- Evitar starvation: un tenant no puede ocupar indefinidamente todos los slots
  si existen jobs disponibles de otro tenant.
- Configurar y validar límites de concurrencia global, por identidad, batch,
  pool SQLx, timeout, lease, heartbeat y grace de shutdown.
- Demostrar con PostgreSQL real que dos réplicas no ejecutan simultáneamente el
  mismo job ni exceden el límite por identidad, y que tenants distintos pueden
  progresar concurrentemente.

### 5. Atención auditada de MANUAL_REVIEW y DEAD

- Añadir endpoints administrativos autenticados y tenant-scoped para listar,
  consultar y actuar sobre jobs `MANUAL_REVIEW`/`DEAD`.
- Acciones permitidas:
  - `requeue`: solo para repetir una consulta idempotente y no emisora después
    de registrar motivo humano;
  - `cancel`: cerrar el job sin cambiar el hecho fiscal;
  - `acknowledge`: registrar que el caso fue atendido sin inventar un resultado.
- Prohibir desde estas rutas cualquier emisión, cambio de `UNKNOWN` a `ERROR`,
  edición de identidad/payload o transición fiscal manual a aceptado/rechazado.
- Registrar actor, tenant, acción, motivo, estado anterior/nuevo, timestamp y
  correlation ID en historial inmutable.
- Toda consulta y acción filtra tenant en la sentencia; conocer un UUID de otro
  tenant devuelve no encontrado y no filtra datos.

### 6. Retención y archivado

- Definir política configurable y documentada para jobs e intentos finales.
- Nunca purgar jobs activos, `MANUAL_REVIEW`, `DEAD` no atendidos ni registros
  dentro de la ventana de auditoría.
- Archivar primero un resumen sanitizado e inmutable antes de eliminar detalle
  elegible. El archivo conserva identidad técnica, outcome, tiempos, actor y
  hashes, no secretos ni payload fiscal completo.
- Ejecutar retención por batches acotados, idempotentes y tenant-aware, con
  dry-run, métricas y auditoría. Fallar cerrado si el archivo no se confirma.
- La migración debe tener downgrade seguro cuando no existan filas dependientes;
  con historial debe exigir exportación/migración compensatoria, nunca borrarlo.

### 7. Caos controlado y operación productiva

- Pruebas deterministas de: muerte después del claim, muerte después de aplicar
  transición antes de completar job, lease vencido, heartbeat perdido, timeout
  API/adaptador, respuesta inválida, PostgreSQL temporalmente indisponible,
  shutdown y reinicio con backlog.
- Ninguna prueba automática emite a SUNAT producción. Una validación productiva
  real requiere aprobación humana, documento autorizado y checklist del runbook.
- Documentar despliegue gradual, capacidad PostgreSQL, secretos, dashboards,
  alertas, kill switch, rollback y recuperación.
- Kill switch: detener nuevos claims sin borrar jobs ni modificar documentos;
  conciliación manual existente permanece disponible.

## OUT OF SCOPE

- Emisión inicial asíncrona de facturas, boletas, notas o GRE.
- Reenvío automático o manual de una emisión `UNKNOWN`.
- Hacer que “documento no encontrado” pruebe que SUNAT nunca lo recibió.
- Crear una factura/boleta sustituta o reutilizar su serie-correlativo.
- Cambiar UBL, firma, CDR, reglas tributarias o protocolos SUNAT en Rust.
- Dar certificados, credenciales SOL o tokens OAuth al worker.
- Reemplazar Greenter o implementar un cliente SUNAT en Rust.
- Añadir Redis, Dramatiq, Kafka, RabbitMQ, SQS u otro broker.
- Interpretar un agotamiento de intentos como rechazo fiscal.
- Soportar un mecanismo SUNAT futuro sin contrato e invariantes específicos.
- Emitir contra SUNAT producción como parte de `VERIFICATION`.

## CONTRACT

Precondiciones:

- A.SPEC 0066 y 0066.5 implementadas y sus suites en verde.
- PostgreSQL disponible con migraciones de `ventas`, `gre` y `fiscal_queue`.
- El endpoint `/documents/status` consulta por identidad sin emitir.
- API y worker comparten un token interno no vacío; las rutas administrativas
  usan autenticación y permisos de usuario, no el token del worker.

Postcondiciones:

1. Cada factura/boleta `UNKNOWN` tiene como máximo un job activo del tipo
   correspondiente; transición y enqueue comparten transacción.
2. El sweeper repara jobs ausentes sin duplicar.
3. Executor y rutas operativas validan tenant, RUC, entorno, identidad y hash.
4. Ninguna ruta de conciliación, requeue o recuperación alcanza emisión/retry.
5. Evidencia concluyente actualiza una sola vez el documento y sus artefactos;
   incertidumbre conserva `UNKNOWN`.
6. Caída y lease vencido permiten que otra réplica continúe sin duplicar la
   transición ni cruzar tenants.
7. Readiness y métricas permiten detectar backlog, leases y casos manuales sin
   exponer datos fiscales sensibles.
8. Toda acción humana queda auditada y no puede inventar un estado tributario.
9. Retención solo elimina detalle final elegible después de archivado confirmado.
10. Detener workers no pierde jobs ni altera emisión síncrona o conciliación
    manual existente.

## INVARIANTS

```yaml
invariants:
  - id: INV-01-unknown-never-emits
    statement: "UNKNOWN solo consulta o pasa a revisión; nunca emite ni usa retry_emission."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_emission_reconciliation_no_resend.py plugins/fiscal_queue/tests -q"
  - id: INV-02-transactional-enqueue
    statement: "La transición a UNKNOWN y su job se confirman o revierten juntos."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_emission_reconciliation_postgres.py -q"
  - id: INV-03-tenant-isolation
    statement: "Claims, ejecución y operación administrativa nunca leen ni alteran otro tenant."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests -q"
  - id: INV-04-at-least-once-idempotent
    statement: "Repetir después de aplicar resultado no repite consulta ni transición final."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests/test_emission_executor.py -q"
  - id: INV-05-uncertainty-is-not-rejection
    statement: "No encontrado, timeout, agotamiento y fallos técnicos conservan UNKNOWN o revisión humana."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests/test_emission_executor.py -q"
  - id: INV-06-gre-and-notes-regression
    statement: "GRE y notas mantienen seguimiento/conciliación no emisora existentes."
    test: ".venv/bin/python -m pytest plugins/gre/tests plugins/ventas/facturacion/tests/test_credit_note_reconcile_no_resend.py plugins/ventas/facturacion/tests/test_debit_note_reconcile_no_resend.py -q"
  - id: INV-07-greenter-authority
    statement: "Rust no implementa SUNAT, UBL, firma, OAuth o CDR."
    test: "cargo test --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-08-postgres-only-queue
    statement: "No se añade otro broker o coordinador durable."
    test: "cargo tree --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-09-horizontal-safety
    statement: "Dos réplicas respetan claim único, lease y límite por identidad."
    test: "cargo test --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-10-operational-endpoints
    statement: "Health/readiness/métricas no exponen API fiscal ni datos sensibles."
    test: "cargo test --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-11-audited-human-actions
    statement: "Requeue/cancel/ack requieren tenant, actor y motivo y no alteran hechos fiscales."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests/test_admin_operations.py -q"
  - id: INV-12-safe-retention
    statement: "Retención jamás purga activos o casos manuales sin atender y archiva antes de borrar."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests/test_retention_postgres.py -q"
  - id: INV-13-public-fiscal-contracts
    statement: "Rutas públicas existentes de emisión, GRE y notas permanecen compatibles."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests plugins/gre/tests -q"
  - id: INV-14-no-production-emission
    statement: "La verificación automatizada no emite contra SUNAT producción."
    test: "Todas las pruebas live productivas están excluidas de VERIFICATION."
  - id: INV-15-no-kernel-change
    statement: "El kernel y event_outbox no se modifican."
    test: "git diff --exit-code -- vendor/systutor-core"
```

## VERIFICATION

Ejecutar desde la raíz:

```bash
cargo fmt --manifest-path services/sunat-worker/Cargo.toml -- --check
cargo clippy --manifest-path services/sunat-worker/Cargo.toml --all-targets -- -D warnings
cargo test --manifest-path services/sunat-worker/Cargo.toml
.venv/bin/python -m pytest plugins/fiscal_queue/tests -q
.venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
.venv/bin/python -m pytest plugins/gre/tests -q
.venv/bin/python -m pytest plugins/fiscal_queue/tests/test_multi_replica_postgres.py plugins/fiscal_queue/tests/test_retention_postgres.py plugins/ventas/facturacion/tests/test_emission_reconciliation_postgres.py -q
npm run typecheck
npm --prefix apps/web run build
git diff --check
git diff --exit-code -- vendor/systutor-core services/greenter-adapter
```

Las pruebas PostgreSQL usan schemas temporales y limpian sus datos. Si
PostgreSQL no está disponible, fallan; no se sustituyen silenciosamente por
SQLite o mocks. HTTP SUNAT/Greenter se simula en tests automáticos. La evidencia
de caos debe incluir al menos dos procesos/runners y PostgreSQL real, pero nunca
una emisión productiva.

## ROLLBACK

1. Activar el kill switch y detener nuevos claims; esperar el grace period o
   dejar vencer leases.
2. Mantener jobs y documentos intactos; no convertir `UNKNOWN` ni borrar
   historial para facilitar rollback.
3. Retirar endpoints operativos y desplegar la versión anterior del worker/API.
   Emisión síncrona y conciliación manual existentes continúan.
4. La migración solo puede bajar si no existen jobs/tipos/archivos/acciones de
   esta A.SPEC. Con datos, exportar y auditar, luego usar migración compensatoria.
5. No revertir estados, CDR ni artefactos ya conciliados: son hechos fiscales.
6. La retención ya ejecutada no es reversible desde la tabla activa; restaurar
   únicamente desde el archivo verificado preservando trazabilidad.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0067-documentos-generales-operacion-productiva.md
    - plugins/fiscal_queue/**
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
    - plugins/ventas/facturacion/backend/schemas/orders.py
    - plugins/ventas/facturacion/tests/**
    - plugins/ventas/plugin.json
    - plugins/ventas/backend/plugin.py
    - services/sunat-worker/**
    - apps/web/src/**/fiscal*
    - apps/web/src/**/Fiscal*
    - docs/doc-rust-worker.md
    - docs/retry-emission-risk.md
    - docs/sunat-worker-operations.md
    - package.json
    - package-lock.json
  prohibited:
    - services/greenter-adapter/**
    - vendor/systutor-core/**
    - plugins/gre/**
    - plugins/ventas/facturacion/backend/credit_notes/**
    - plugins/ventas/facturacion/backend/debit_notes/**
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/migrations/0001_*.py
    - event_outbox
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - PostgreSQL fiscal queue schema and job lifecycle
    - Invoice and receipt UNKNOWN transitions
    - Rust worker HTTP server, scheduling and concurrency
    - Administrative fiscal queue operations
    - Retention and archival
  indirect:
    - PostgreSQL connection and storage capacity
    - Internal API and Greenter consultation load
    - Multi-tenant fiscal operations and on-call workflow
    - Deployment, dashboards and alerts
  must_not_affect:
    - Initial synchronous emission and retry safety from 0066.5
    - GRE ticket processing
    - Credit/debit note reconciliation
    - Greenter adapter, UBL, signing, OAuth and CDR interpretation
    - Existing public fiscal routes and schemas
    - SYSTUTOR kernel and event_outbox
    - Non-fiscal ventas behavior
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0065, 0066, "0066.5"]
  must_compose_with:
    - Existing synchronous invoice and receipt emission
    - Existing GRE ticket recovery
    - Existing credit and debit note reconciliation
  systemic_invariants:
    - Fiscal uncertainty never authorizes resend
    - PostgreSQL remains the only durable queue and coordination store
    - Greenter remains the sole SUNAT implementation
    - Every remote fiscal operation is idempotent or consultation-only
  composition_checks:
    - cargo test --manifest-path services/sunat-worker/Cargo.toml
    - .venv/bin/python -m pytest plugins/fiscal_queue/tests plugins/ventas/facturacion/tests plugins/gre/tests -q
    - npm run typecheck
    - npm --prefix apps/web run build
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/fiscal_queue/backend/services/executor.py
    - plugins/fiscal_queue/backend/services/sweeper.py
    - plugins/fiscal_queue/backend/services/operations.py
    - plugins/fiscal_queue/backend/services/retention.py
    - services/sunat-worker/src/runner.rs
    - services/sunat-worker/src/health.rs
    - services/sunat-worker/src/metrics.rs
```

## Traceability

- Requirement: `docs/doc-rust-worker.md`, “A.SPEC 2 — Documentos generales y operación productiva”; alcance completo elegido por Lucas el 2026-12-03.
- owner: Lucas (solicitante)
- approver: Lucas (solicitante)
- Commit: pendiente
- Deployment: API SYSTUTOR, migración `fiscal_queue`, binario `sunat-worker`, endpoints operativos, dashboards/alertas y runbook. Producción requiere aprobación humana y despliegue gradual.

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
