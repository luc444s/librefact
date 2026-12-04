# A.SPEC 0070 — Implementar anulaciones fiscales RA y RC

> `risk: high` — Incorpora entidad y migración fiscal, transmisión SUNAT y conciliación asíncrona. `approver:` humano obligatorio.

## WHY

LibreFact no puede solicitar ni seguir anulaciones tributarias. Debe incorporar comunicaciones de baja RA y anulaciones de boletas mediante RC sin confundirlas con notas de crédito o cancelaciones comerciales, reutilizando Greenter, PostgreSQL y el worker fiscal existentes.

## WHAT

Implementar un MVP backend end-to-end que crea una entidad fiscal independiente vinculada a un `FiscalEmission`, valida elegibilidad básica y reglas normativas versionadas, genera/firma/envía RA o RC mediante Greenter, persiste XML/ticket/CDR/hashes, y consulta tickets de forma durable mediante `fiscal_jobs` y el worker Rust existente.

## SCOPE

- Entidad `FiscalAnnulment` y secuencia independiente RA/RC por tenant, RUC, entorno, tipo y fecha.
- Migración reversible con constraints de identidad, idempotencia, referencia al original y estados separados.
- API FastAPI para solicitar y consultar anulaciones y artefactos, tenant-scoped y protegida con permisos fiscales existentes.
- Validación explícita: original existente y aceptado, RUC/entorno consistentes, RA para documentos elegibles y RC estado `3` para boletas; motivos no vacíos y plazo evaluado por reglas versionadas con zona horaria Perú.
- DTO interno estable; RA usa `Voided`/`VoidedDetail`; RC usa `Summary`/`SummaryDetail::setEstado('3')`.
- Adaptador PHP existente: preparar XML firmado antes de envío, enviar con Greenter, devolver XML/hash, ticket o CDR; endpoint separado de consulta por ticket con `getStatus($ticket)`.
- Persistencia durable de XML firmado antes del transporte; ticket, CDR, respuestas sanitizadas y SHA-256.
- Creación atómica de job `ANNULMENT_TICKET_STATUS` al persistir ticket; executor idempotente y worker Rust existente sin polling bloqueante.
- Manejo de timeout/resultado ambiguo como `UNKNOWN`, sin reenvío automático; consulta/reintento por ticket y `MANUAL_REVIEW` al agotar.
- Auditoría/correlation ID usando mecanismos existentes y tests de idempotencia, concurrencia, multi-tenant, estados y artefactos.
- Test live opt-in para RA y RC contra SUNAT BETA; debe distinguir `PASS`, `FAIL` y `NOT_RUN`, conservar evidencia y verificar consulta por ticket sin sustituirla por consulta individual.
- Extensión focalizada de Fiscal Chaos Suite con invariantes de no reenvío, tenant, correlativo, artefactos, ticket y separación comercial.

## OUT OF SCOPE

- UI, producción, Nubefact, cancelación comercial, notas de crédito/débito, reversión de stock/caja/cobranza.
- Un nuevo broker, Redis, Dramatiq, otro worker, UBL/firma/SOAP reimplementados fuera de Greenter.
- Fallback entre proveedores o reenvío automático después de timeout/resultado ambiguo.
- Declarar SUNAT BETA validado cuando el test live no se ejecutó o no confirmó RA y RC por ticket.
- Reglas no respaldadas por la matriz normativa incluida; casos normativos no demostrados deben rechazarse de forma segura.

## CONTRACT

### Solicitud

- `POST /api/fiscal/annulments` requiere `Idempotency-Key`, original, motivo y correlation ID opcional.
- FastAPI obtiene tenant del contexto, nunca del payload. La misma clave+payload devuelve la misma entidad; misma clave con payload distinto responde conflicto.
- El servidor determina RA/RC desde el tipo SUNAT del original: boleta `03` usa RC estado `3`; los tipos RA admitidos provienen de reglas versionadas. No acepta elección arbitraria del cliente.
- Solo un original `ACCEPTED`/`ACCEPTED_WITH_OBSERVATIONS` y no reservado por otra anulación activa puede solicitarse. El original no cambia de estado de aceptación.

### Transmisión y artefactos

- Greenter 5.5 instalado es la única implementación de XML, firma y SOAP.
- XML firmado y hash quedan persistidos antes del envío. Una vez iniciado el envío, la entidad jamás se regenera o reenvía automáticamente.
- Ticket no significa anulación aceptada: deja `tax_status=PENDING`, crea job atómico y permite consultas posteriores.
- CDR concluyente persiste ZIP, hash, código/descripción/observaciones y transición terminal.

### Consulta

- `ANNULMENT_TICKET_STATUS` contiene entity ID, ticket esperado y payload/XML hash, sin secretos.
- Executor valida lease, tenant, RUC, entorno, ticket y hash bajo lock, llama solo consulta por ticket y traduce procesamiento a retry con backoff.
- Timeout/error técnico conserva `UNKNOWN/PENDING`; nunca se clasifica como rechazo ni dispara envío.

### Estados mínimos

- `transport_status`: `PENDING`, `PREPARED`, `SENDING`, `SENT`, `TIMEOUT`, `ERROR`.
- `tax_status`: `PENDING`, `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS`, `REJECTED`, `UNKNOWN`.
- El estado del comprobante original permanece inmutable; la anulación aceptada se consulta a través de su entidad relacionada.

## INVARIANTS

```yaml
invariants:
  - id: ANN-NO-COMMERCIAL-EFFECTS
    statement: Solicitar o aceptar una anulación no muta ventas, stock, caja, cobranza ni crea notas.
    verification: Tests comprueban ausencia de escrituras/entidades relacionadas y diff no modifica lógica comercial.
  - id: ANN-ORIGINAL-ACCEPTANCE-PRESERVED
    statement: El estado ACCEPTED del FiscalEmission original nunca se reemplaza por VOID/REJECTED.
    verification: Test E2E local comprueba estado original antes y después de aceptación simulada.
  - id: ANN-NO-AMBIGUOUS-RESEND
    statement: Timeout, respuesta perdida, lease vencido o job duplicado nunca invoca nuevamente send.
    verification: Tests de servicio/executor/chaos cuentan exactamente un envío y múltiples consultas.
  - id: ANN-TENANT-ISOLATION
    statement: Ninguna solicitud, lectura, artefacto o job cruza tenant, RUC o entorno.
    verification: Tests negativos con IDs conocidos de otro tenant.
  - id: ANN-IDEMPOTENCY
    statement: Misma key+payload produce una entidad/correlativo/envío; key+payload distinto es conflicto.
    verification: Test concurrente PostgreSQL y test API.
  - id: ANN-ARTIFACT-INTEGRITY
    statement: XML firmado precede al envío y XML/CDR conservan hashes SHA-256 verificables.
    verification: Tests de orden de operaciones y recálculo de hashes.
  - id: ANN-TICKET-NOT-ACCEPTANCE
    statement: Recibir ticket solo produce PENDING y job; únicamente CDR concluyente produce estado terminal.
    verification: Tests de adapter y executor para procesamiento, aceptación y rechazo.
  - id: ANN-EXISTING-FISCAL-FLOWS
    statement: Factura, boleta, NC, ND y GRE conservan rutas, estados y tests existentes.
    verification: Suites focalizadas existentes pasan sin cambios contractuales.
```

## VERIFICATION

```bash
git diff --check
python -m pytest -q plugins/fiscal_annulments/tests plugins/fiscal_queue/tests
cd services/greenter-adapter && composer test -- --filter 'FiscalAnnulment|Voided|Summary'
cd services/sunat-worker && cargo test
python scripts/fiscal_chaos_suite.py self-test --annulments 4 --min-duration 5 --min-interval 0.01 --skip-worker-build
python -m pytest -q plugins/ventas/facturacion/tests plugins/gre/tests
```

Test live, solo con autorización y secretos presentes; ausencia debe producir `NOT_RUN` y no fallo engañoso:

```bash
test "${FISCAL_ANNULMENTS_ALLOW_REAL_SUNAT_BETA:-0}" != 1 || python -m pytest -q -m sunat_beta_live plugins/fiscal_annulments/tests/test_sunat_beta_live.py
```

## ROLLBACK

Deshabilitar rutas de solicitud y creación de jobs antes de desplegar rollback. Drenar/dejar en revisión jobs activos; exportar XML/CDR/tickets/auditoría. El downgrade solo elimina tablas/constraints si no existen anulaciones, jobs ni artefactos; en otro caso aborta sin borrar evidencia. La verificación debe ejecutar upgrade→tests→downgrade en DB aislada.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0070-implementar-anulaciones-fiscales-ra-rc.md
    - A-SPECS/INDEX.md
    - docs/fiscal-annulments-plan.md
    - docs/fiscal-annulments-normative-matrix.md
    - docs/fiscal-chaos-suite.md
    - plugins/fiscal_annulments/**
    - plugins/fiscal_queue/backend/models.py
    - plugins/fiscal_queue/backend/services/queue.py
    - plugins/fiscal_queue/backend/services/executor.py
    - plugins/fiscal_queue/backend/services/sweeper.py
    - plugins/fiscal_queue/migrations/**
    - plugins/fiscal_queue/tests/**
    - services/greenter-adapter/router.php
    - services/greenter-adapter/src/Http/FiscalAnnulmentEndpoint.php
    - services/greenter-adapter/src/FiscalAnnulment/**
    - services/greenter-adapter/tests/FiscalAnnulment*.php
    - services/sunat-worker/src/**
    - services/sunat-worker/tests/**
    - scripts/fiscal_chaos_suite.py
  prohibited:
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/commerce/**
    - plugins/crm/**
    - apps/web/**
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/vendor/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - dominio fiscal de anulaciones
    - adaptador Greenter RA/RC
    - cola fiscal y executor
    - worker Rust y Fiscal Chaos Suite
  indirect:
    - configuración SUNAT/certificados y almacenamiento de artefactos
    - carga y prioridades de fiscal_jobs
  must_not_affect:
    - facturas y boletas originales
    - notas de crédito y débito
    - GRE
    - ventas, inventario, caja y cobranza
    - frontend
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0066-rust-sunat-worker-gre-recovery
    - 0068-persist-signed-xml-before-sunat-transport
    - 0069-plan-fiscal-annulments
  must_compose_with:
    - fiscal_queue durable jobs and executor
    - greenter-adapter certificate and SOAP configuration
    - fiscal artifact storage
  systemic_invariants:
    - PostgreSQL remains source of truth
    - delivery is at least once but fiscal effect is idempotent
    - ambiguous submission is never resent
  composition_checks:
    - all VERIFICATION commands pass
    - live result is reported separately as PASS, FAIL or NOT_RUN
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: Una entidad de anulación cohesiva; Greenter técnico y orquestación FastAPI permanecen separados.
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/fiscal_annulments/backend/services/
    - services/greenter-adapter/src/FiscalAnnulment/
```

## Traceability

- Requirement: Implementar anulaciones RA/RC con Greenter, ticket asíncrono, persistencia durable, normativa, BETA y caos.
- owner: equipo fiscal LibreFact
- approver: usuario solicitante
- Commit:
- Deployment: Backend/API/adaptador/worker; producción bloqueada hasta evidencia BETA y aprobación explícita.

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
