# A.SPEC 0098 — Reemisión controlada de boletas REJECTED por 3111 de operaciones gratuitas

> `risk: high` — Reenvía a SUNAT comprobantes rechazados reutilizando su correlativo original, con dry-run, bloqueo e idempotencia.
>
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El adaptador corregido (`c3f716c`) calcula el IGV de líneas gratuitas gravadas (afectación 11–16), pero algunas boletas ya fueron rechazadas por SUNAT con CDR `3111` (`Tributo: 9996`, `TaxAmount 0.00`). El worker solo reconcilia `UNKNOWN`; se necesita recuperarlas desde el backend reutilizando el correlativo original, de forma controlada, auditada y sin tocar rechazos ajenos.

## WHAT

El backend expone una operación administrativa de reemisión de emisiones `REJECTED` con CDR `3111` que verifica evidencia exacta del bug `9996`/`TaxAmount=0`, valida plazo y permiso de reutilización de correlativo, archiva XML/CDR previos, regenera y firma el XML con el adaptador corregido y reenvía la misma identidad. Soporta `dry_run`, prueba de una emisión y lote acotado; usa bloqueo por emisión e idempotencia; no modifica al worker Rust ni reemite rechazos por otras causas.

## SCOPE

- Nuevo servicio backend `plugins/ventas/facturacion/backend/services/reissue.py` con:
  - `inspect_reissue_3111(db, emission)` / `list_reissue_3111_candidates(...)`: eligibilidad estricta:
    - `status = 'REJECTED'`, `document_type IN ('FACTURA','BOLETA')`.
    - `cdr_response_code = '3111'` y descripción/observaciones contienen `9996` y `3111`.
    - XML previo existente y válido en storage contiene al menos una línea con tributo `9996`, `TaxableAmount > 0`, `TaxAmount = 0.00`, afectación gratuita gravada (`11`–`16`).
    - Sin CDR final de aceptación; `attempt_count >= 1`.
    - Antigüedad desde `last_attempt_at`/`created_at` menor o igual al plazo configurable `LIBREFACT_REISSUE_3111_MAX_AGE_HOURS` (default 72).
    - Reutilización del correlativo permitida solo con flag explícito de confirmación (`confirm_reuse_correlative=true`) y configuración `LIBREFACT_REISSUE_3111_ALLOW_SAME_CORRELATIVE=1`; si falta, `dry_run` lo reporta como bloqueado y el live devuelve 409.
  - `archive_previous_artifacts(emission, ...)`: copia XML y CDR previos a `storage/sunat/audit/rejected/<emission_id>/<timestamp>-<hash>.*` y escribe `metadata.json` con metadata del rechazo original; nunca borra los archivos originales hasta copiarlos correctamente.
  - `reissue_3111(db, emission, *, confirm_reuse_correlative)`:
    - bloqueo por emisión (advisory lock en PostgreSQL o lock de fila equivalente; en SQLite fallback para tests),
    - idempotente: si la emisión ya no está `REJECTED`/3111 o el lock no se obtiene, no hace nada,
    - archiva artefactos, limpia únicamente metadatos de XML/CDR y llama a `retry_emission` para regenerar/firmar/enviar con el adaptador corregido y la misma serie/número,
    - no altera `request_payload` ni importes comerciales (solo el cálculo de IGV de línea gratuita en el adaptador),
    - devuelve estado/resultado de la emisión.
- Endpoint administrativo en `plugins/ventas/facturacion/backend/routers/emissions.py`:
  - `POST /emissions/reissue-3111` (definido antes de `/{emission_id}`), protegido con `ventas.order.manage`.
  - Request `{ "dry_run": bool, "emission_id": str | null, "limit": int = 5, "confirm_reuse_correlative": bool = false }`.
  - `dry_run=true` devuelve candidatos elegibles y motivos de rechazo/bloqueo sin modificar nada.
  - `dry_run=false` exige `confirm_reuse_correlative=true`; si `emission_id` viene, procesa solo esa (prueba de un comprobante); si no, procesa hasta `limit` (máx 20).
- Schemas en `plugins/ventas/facturacion/backend/schemas/` (o `schemas.py`) para request/response.
- Tests unitarios con SQLite/temporales para eligibilidad, XML/CDR archivado, dry-run, confirmación, bloqueo/idempotencia, no elegibilidad de otros códigos (`2640`, `3110`, etc.) y regeneración con XML corregido.
- No modificar `services/sunat-worker/**` ni `plugins/fiscal_queue/**`.

## OUT OF SCOPE

- Reemitir `REJECTED` por códigos distintos de `3111` o sin evidencia `9996`.
- Cambiar el worker Rust, el scheduler o la cola.
- Modificar el importe de líneas no gratuitas o el total comercial del cliente.
- Crear un nuevo binario Rust o migración de esquema.
- Ejecutar live automáticamente desde el deploy; el live requiere confirmación explícita.

## CONTRACT

- `dry_run=true` no modifica DB ni archivos ni llama al adaptador/SUNAT.
- `dry_run=false` sin `confirm_reuse_correlative=true` → HTTP 409.
- `dry_run=false` con emisión no elegible → HTTP 409 con motivo; no cambia su estado.
- Elegible: se archivan XML/CDR previos, se limpia el XML/CDR de la emisión, se invoca `retry_emission` (que regenera XML, firma y envía la misma serie/número), y se devuelve la emisión resultante.
- Idempotencia: una segunda invocación sobre la misma emisión tras reemisión no la vuelve a procesar si ya no está `REJECTED`/3111.
- La emisión `REJECTED` que no cumpla filtro permanece intacta.
- Respuesta live: `{ "dry_run": false, "processed": n, "results": [{ "emission_id": "...", "status": "...", "reissued": true|false, "reason": "..." }] }`.

## INVARIANTS

```yaml
invariants:
  - "El worker Rust sigue siendo exclusivamente de reconciliación y no se modifica."
  - "No se reemiten rechazos con códigos distintos de 3111 ni sin evidencia XML tributo 9996 / TaxAmount 0.00."
  - "Los XML y CDR originales del rechazo quedan preservados en storage/sunat/audit/rejected/."
  - "El correlativo/serie original solo se reutiliza con confirmación explícita y flag de configuración."
  - "No se modifican los importes comerciales del payload ni el total a pagar de líneas no gratuitas."
  - "La operación no se ejecuta automáticamente en el deploy ni desde el worker."
  - "Errores y respuestas no exponen secretos ni certificados."
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
cd services/greenter-adapter && vendor/bin/phpunit tests
git diff --check
```

## ROLLBACK

- Revertir el commit elimina el servicio/endpoint; no hay migración de esquema.
- Los XML/CDR archivados permanecen disponibles para auditoría; las emisiones ya reemitidas conservarán su estado fiscal real y no se revierten automáticamente.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/facturacion/backend/services/reissue.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
    - plugins/ventas/facturacion/backend/schemas.py
    - plugins/ventas/facturacion/backend/schemas/**
    - plugins/ventas/facturacion/tests/**
  prohibited:
    - services/sunat-worker/**
    - plugins/fiscal_queue/**
    - plugins/nubefact_compat/**
    - plugins/gre/**
    - plugins/fiscal_annulments/**
    - services/greenter-adapter/**
    - secrets/**
    - .env
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - emisiones REJECTED 3111 de operaciones gratuitas
    - storage/sunat/audit/rejected/
  indirect:
    - adaptador Greenter en regeneración/firma/envío
    - pedidos e importes asociados
  must_not_affect:
    - services/sunat-worker/**
    - plugins/fiscal_queue/**
    - emisiones UNKNOWN/ACCEPTED/ERROR
    - rechazos con código distinto de 3111
    - importes comerciales de líneas no gratuitas
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0096
    - 0097
  must_compose_with:
    - 0096
  systemic_invariants:
    - "La reemisión usa los datos originales persistidos y el adaptador corregido de 0096/c3f716c."
    - "El worker de 0097 no participa en la reemisión."
  composition_checks:
    - "Un XML rechazado 3111 con línea 9996 TaxAmount 0.00 es elegible en dry-run."
    - "Tras reemitir, el XML nuevo conserva serie/número y tiene IGV gratuito calculado > 0."
    - "El CDR/XML anterior sigue existiendo bajo storage/sunat/audit/rejected/."
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/reissue.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
```

## Traceability

- Requirement: recuperación controlada backend de comprobantes REJECTED 3111 causados por bug de operaciones gratuitas del adaptador, con dry-run, prueba individual, idempotencia, bloqueo, archivo de XML/CDR previos y sin tocar al worker de reconciliación.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: pendiente
- Deployment: pendiente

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
