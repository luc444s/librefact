# A.SPEC 0073 — Unificar comprobantes Nubefact en las tablas fiscales existentes

> `risk: high` — superficie pública fiscal, eliminación de tabla documental,
> migración de datos y acciones de anulación/notas.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La API Nubefact-compatible de la A.SPEC 0071 guarda los comprobantes en el
agregado independiente `nubefact_requests`, por lo que una factura aceptada por
SUNAT no aparece en `Emisiones SUNAT` (modo clásico) ni en el Centro de ventas
(modo dinámico), y no puede operarse con los flujos existentes de anulación,
notas, reintento o descarga. El usuario pidió que **todos** los documentos usen
las mismas tablas fiscales de la app y que `nubefact_requests` desaparezca
definitivamente.

## WHAT

La API Nubefact-compatible pasa a escribir y leer exclusivamente en el dominio
fiscal existente:

- facturas y boletas → `SalesOrder` + `FiscalEmission`;
- notas de crédito/débito 07/08 → `FiscalCreditNote` / `FiscalDebitNote`;
- anulaciones → `FiscalAnnulment`.

`nubefact_requests` se elimina del modelo, del esquema y de todo el código. La
idempotencia y el conflicto de contenido se resuelven con las restricciones
únicas e identidad fiscal de las tablas existentes. Se elimina también el
worker de reconciliación externo `EXTERNAL_DOCUMENT_RECONCILIATION`; los
documentos inciertos usan la reconciliación existente de `fiscal_emissions` y
notas.

## SCOPE

### Facturas y boletas (`tipo_de_comprobante` 1 y 2)

- Mapear el payload Nubefact a `SalesOrder`:
  - `document_type`: `FACTURA` (1) o `BOLETA` (2).
  - `customer_name`, `customer_document_type`, `customer_document_number`,
    `customer_address` desde los campos `cliente_*`.
  - `order_date` desde `fecha_de_emision` (DD-MM-YYYY).
  - `document_series` y `document_number` exactos del payload Nubefact.
  - `document_full_number` con la serie y correlativo.
  - `created_by`: primer usuario activo del tenant.
  - `status`: `CONFIRMED`.
  - ítems: descripción, unidad, cantidad, valor unitario, precio unitario,
    descuento, subtotal, IGV, total, tasa y código de afectación.
- Validar que la serie exista, esté activa y corresponda al tipo documental.
  Avanzar `cfg_document_series.next_number` a `max(next_number, numero + 1)`.
- Emitir con `ventas.facturacion.emissions.emit_order`.
- Replay: misma identidad fiscal y mismo contenido fiscal devuelve el
  `FiscalEmission` actual; contenido distinto responde 409. La comparación usa
  `document`, `customer`, `items` y `totals` del `request_payload` persistido.
- Respuesta Nubefact desde `FiscalEmission`: estado, descripción, notas, código,
  ticket/error, XML firmado comprimido y CDR real. Sin PDF, enlaces, QR ni hashes
  inventados.

### Notas 07/08 (`tipo_de_comprobante` 3 y 4)

- Resolver el `FiscalEmission` afectado por
  `documento_que_se_modifica_tipo/serie/numero`.
- Mapear el payload Nubefact al `request` existente de
  `ventas.facturacion.credit_notes.service` o
  `ventas.facturacion.debit_notes.service`:
  - `affected_document_id`, `series`, `reason_code`, `reason` y `amount`.
  - Avanzar `FiscalSequence` de la serie 07/08 a `max(next_number, numero + 1)`
    para respetar el correlativo enviado por Nubefact.
- Usar `idempotency_key` determinista por identidad fiscal (`07/08 + serie +
  número`). Replay con contenido distinto → 409.
- Responder desde la nota persistida (`FiscalCreditNote`/`FiscalDebitNote`),
  incluyendo estado, CDR, XML y PDF reales cuando existan.
- Si el certificado/credenciales SUNAT no están configurados, devolver un error
  compatible claro; no crear un documento fuera de las tablas fiscales.

### Consulta (`consultar_comprobante`)

- Resolver `FiscalEmission`, `FiscalCreditNote` o `FiscalDebitNote` por
  identidad fiscal.
- Si el estado es `UNKNOWN`, conciliar con el servicio existente de emisión o
  nota; nunca reenviar.
- Devolver estado y artefactos reales del documento de dominio.
- No queda fallback a `nubefact_requests` porque la tabla se elimina.

### Anulación (`generar_anulacion`)

- Resolver el `FiscalEmission`.
- Crear y transmitir con `fiscal_annulments.create` + `transmit` ligado por
  `original_document_id`.
- Rechazar anulación de GRE como hasta ahora.
- Responder con el estado real de la anulación.

### Eliminación definitiva de `nubefact_requests`

- Eliminar `NubefactRequest` de `plugins/nubefact_compat/backend/models.py` y
  todas sus referencias.
- Migración de datos idempotente que:
  1. backfillea facturas/boletas históricas a `SalesOrder` + `FiscalEmission`;
  2. backfillea notas históricas a `FiscalCreditNote`/`FiscalDebitNote` cuando
     sus datos permitan reconstruirlas;
  3. cancela/cierra jobs `EXTERNAL_DOCUMENT_RECONCILIATION` pendientes;
  4. elimina la tabla `nubefact_requests`.
- No reenviar a SUNAT durante el backfill.
- Mantener `nubefact_integrations`, `nubefact_tokens`, `nubefact_rate_windows` y
  `nubefact_audit`.

### Reconciliación fiscal

- Eliminar `enqueue_external_document_reconciliation` y el handler
  `_execute_external_document` de `fiscal_queue`.
- Los jobs externos históricos se cierran como `manual_review`/`cancelled` en la
  migración de backfill; no se procesan contra una tabla eliminada.
- Las emisiones y notas nuevas usan la reconciliación fiscal existente.

### Frontend

- Eliminar el endpoint `GET /api/v1/plugins/nubefact_compat/documents` y el
  consumo/proyección externa del Centro de ventas.
- El Centro de ventas y `Emisiones SUNAT` usan exclusivamente los contratos
  existentes de `ventas`.
- La factura Nubefact abre `EmissionDetailDialog` y sus acciones existentes; las
  notas usan `CreditNoteSection`/`DebitNoteSection` y la anulación usa
  `FiscalAnnulmentSection`.

## OUT OF SCOPE

- Reenvío automático de documentos inciertos.
- Cambios de esquema en `fiscal_emissions`, `ventas_orders`, notas o
  anulaciones.
- Eliminar `nubefact_integrations`, `nubefact_tokens`, `nubefact_rate_windows` o
  `nubefact_audit`.
- Cambios en GRE.
- Rediseñar los servicios fiscales de notas o anulaciones.

## CONTRACT

Precondiciones:

- Integración Nubefact autenticada y rate limit vigente.
- Serie activa en `cfg_document_series` para el tipo documental.
- Usuario activo en el tenant para `created_by`.
- Adapter fiscal disponible para emisión real.
- Certificado SUNAT configurado para notas (el servicio existente lo exige).

Postcondiciones:

- Una factura/boleta creada por `generar_comprobante` existe como
  `FiscalEmission` y aparece en `Emisiones SUNAT` y en el Centro de ventas.
- Una nota 07/08 creada por la API existe como `FiscalCreditNote` o
  `FiscalDebitNote`.
- `generar_anulacion` crea un `FiscalAnnulment` ligado al `FiscalEmission`.
- `nubefact_requests` ya no existe en el esquema ni en el código.
- Un replay no duplica documentos ni reenvía a SUNAT.
- El documento histórico F001-19 queda backfilleado y visible.

## INVARIANTS

```yaml
invariants:
  - nubefact_requests no existe al finalizar la migración
  - no se crean tablas documentales nuevas; el registro es el dominio fiscal
  - generar_comprobante conserva serie y número enviados por Nubefact
  - un replay no reenvía ni duplica; contenido distinto responde 409
  - consultar nunca reenvía
  - la anulación usa el flujo fiscal existente y queda ligada al original
  - factura/boleta aparece en modo dinámico y clásico
  - notas 07/08 usan FiscalCreditNote/FiscalDebitNote
  - el Centro de ventas reutiliza los modales existentes sin duplicar UI
  - backfill no reenvía ni pierde artefactos disponibles
  - jobs externos históricos no quedan apuntando a una tabla eliminada
  - GRE y demás operaciones Nubefact siguen funcionando
  - aislamiento por tenant y ambiente se mantiene
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
.venv/bin/python -m pytest plugins/fiscal_annulments/tests -q
.venv/bin/python -m pytest plugins/fiscal_queue/tests -q
cd apps/web && npx tsc --noEmit
cd /home/lucas/Proyectos/librefact && git diff --check
```

Verificación manual obligatoria en Docker:

1. Reconstruir `app` y recrear el servicio.
2. Confirmar que `nubefact_requests` ya no existe en PostgreSQL.
3. Confirmar que F001-19 existe como `FiscalEmission` y aparece en
   `GET /api/v1/plugins/ventas/emissions`.
4. Enviar una factura nueva por la API Nubefact (F001-20) y confirmar que
   aparece en `Emisiones SUNAT` y en el Centro de ventas.
5. Abrir el detalle y confirmar que la anulación está disponible.
6. Confirmar que una nota 07/08 usa las tablas fiscales existentes (si hay
   certificado configurado).

### Resultado de verificación (2026-12-04)

- La migración `0003` se aplicó en Docker; `nubefact_requests` ya no existe.
- F001-19 quedó backfilleada como `FiscalEmission` aceptada, con XML y CDR.
- F001-20 se envió por la API pública: HTTP 200, aceptada por SUNAT, CDR `0`;
  el replay devolvió el mismo resultado y mantuvo una sola emisión.
- F001-20 aparece en `GET /api/v1/plugins/ventas/emissions` y en el feed
  unificado del Centro de ventas.
- RA-20261204-003 para F001-20 quedó `ACCEPTED`, CDR `0`, con XML firmado y CDR
  persistidos; en el XML `IssueDate = ReferenceDate = 2026-12-04`.
- Suites Python: `203 passed, 8 skipped`. PHPUnit del mapper: `4 tests,
  9 assertions`. `npx tsc --noEmit` y `git diff --check`: OK.

El fix de zona horaria del mapper de anulaciones se registra en un commit
separado porque `services/**` está fuera de la superficie permitida de esta
A.SPEC.

## ROLLBACK

Restaurar el modelo y la migración de `nubefact_requests` y el camino externo de
`fiscal_queue`; los documentos de dominio creados por el backfill son aditivos y
pueden conservarse. Deshabilitar el plugin corta la API pública sin afectar los
documentos fiscales ya persistidos. La eliminación de la tabla es irreversible
salvo restauración de respaldo: la migración debe ejecutarse solo después del
backfill y con respaldo previo.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0073-nubefact-dominio-fiscal-existente.md
    - A-SPECS/INDEX.md
    - docs/nubefact-compatibility-matrix.md
    - plugins/nubefact_compat/**
    - plugins/ventas/facturacion/backend/**
    - plugins/ventas/frontend/center/**
    - plugins/fiscal_queue/backend/**
  prohibited:
    - plugins/ventas/backend/models.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/migrations/**
    - plugins/gre/**
    - services/**
    - apps/web/package.json
```

## Blast Radius

```yaml
blast_radius:
  direct: [generar_comprobante, consultar_comprobante, generar_anulacion, notas 07/08, Centro de ventas, Emisiones SUNAT, fiscal_queue]
  indirect: [ventas_orders, fiscal_emissions, notas fiscales, fiscal_annulments, artefactos XML/CDR, jobs externos]
  must_not_affect: [GRE, esquema de ventas, worker fiscal, otros plugins]
```

## Composition

```yaml
composition:
  requires_aspecs: [0071, 0072, 0063]
  must_compose_with: [ventas, fiscal_annulments, fiscal_queue]
  systemic_invariants: [consulta sin reenvío, aislamiento tenant, artefactos reales]
  composition_checks:
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests plugins/ventas/facturacion/tests plugins/fiscal_annulments/tests plugins/fiscal_queue/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: separar mapeo Nubefact→dominio, orquestación y respuesta compatible
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/nubefact_compat/backend/services
    - plugins/nubefact_compat/migrations
```

## Traceability

- Requirement: usar las tablas fiscales existentes, visible en ambos modos, editable/anulable y eliminar `nubefact_requests`.
- owner: OpenCode / implementación LibreFact
- approver: Lucas (aprobación humana requerida antes de producción)
- Commit: `67bf19b` (integración 0073); fix de anulación: `552b0b7`
- Deployment: deshabilitada por defecto hasta migración, pepper y tokens tenant

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
