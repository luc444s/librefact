# A.SPEC 0088 — Reenvío manual de una GRE rechazada o con error de transporte

> `risk: normal` — Agrega una acción fiscal explícita sobre documentos GRE.
> No cambia el XML, el adapter ni las reglas SUNAT.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El detalle de GRE permite Emitir (solo borradores PENDING) y Conciliar (solo
con ticket pendiente). Una guía **rechazada por SUNAT** (`CDR 99`, estado
`REJECTED`) o con **error de transporte** no tiene acción disponible, aunque el
usuario necesite reenviarla manualmente, por ejemplo después de corregir el
mapper o la configuración.

## WHAT

1. Nuevo servicio/endpoint `POST /gre/despatches/{id}/resend` que reenvía la
   guía usando el snapshot persistido, solo cuando:
   - `tax_status == "REJECTED"` con `transport_status == "DELIVERED"`, o
   - `transport_status == "TRANSPORT_ERROR"`.
   En cualquier otro estado se rechaza con `409` y un mensaje que indica usar
   Emitir o Conciliar según corresponda.
2. Antes de reenviar se limpian ticket/CDR/observaciones previos y se deja el
   documento en `PENDING`; el nuevo intento sobreescribe el resultado.
3. La acción exige `gre.despatch.manage`, preflight READY, RUC coincidente y
   entorno no productivo. Nunca reenvía estados inciertos (`TIMEOUT`,
   `RECONCILING`, `UNKNOWN`, `SENT`, `PENDING`) para evitar duplicados.
4. Botón **“Reenviar”** en el detalle de GRE, visible solo cuando la guía es
   reenviable; muestra estado de envío y errores sin salir del modal.

## SCOPE

- Servicio `resend_document` y endpoint en `plugins/gre/backend`.
- Helper de elegibilidad y botón en el frontend GRE.
- Tests de servicio/API para estados permitidos y bloqueados.

## OUT OF SCOPE

- Editar el snapshot o los datos de la guía antes de reenviar.
- Reenviar estados inciertos o aceptados.
- Reenviar en producción.
- Cambiar XML, adapter, reglas SUNAT o series/correlativos.
- Reintentos automáticos o colas nuevas.

## CONTRACT

- `REJECTED` + `DELIVERED` → reenvío permitido.
- `TRANSPORT_ERROR` → reenvío permitido.
- `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS`, `PENDING`, `SENT`, `TIMEOUT`,
  `RECONCILING`, `UNKNOWN` → `409`, sin llamar al adapter.
- Producción → error de producción, sin envío.
- Un reenvío incrementa `attempt_count`, reemplaza ticket/CDR previos y dispara
  exactamente una llamada al adapter.
- El documento sigue siendo el mismo `id`, serie y correlativo.
- El botón solo aparece si la guía es reenviable.

## INVARIANTS

```yaml
invariants:
  - No se reenvían guías aceptadas ni estados inciertos.
  - No cambia serie, correlativo ni snapshot.
  - No se emite en producción.
  - El preflight y la identidad del RUC se validan antes de enviar.
  - Un error del nuevo intento no borra el documento ni su trazabilidad.
  - No se exponen secretos ni credenciales.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/gre/tests -q
cd apps/web && npx tsc --noEmit
```

## ROLLBACK

- Revertir el commit elimina el botón y el endpoint; no hay migración de datos.
- Los documentos y sus estados quedan como estaban.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0088-gre-reenvio-manual.md
    - A-SPECS/INDEX.md
    - plugins/gre/backend/services/documents.py
    - plugins/gre/backend/router.py
    - plugins/gre/backend/schemas.py
    - plugins/gre/tests/test_gre_emission.py
    - plugins/gre/tests/test_gre_api.py
    - plugins/gre/frontend/api.ts
    - plugins/gre/frontend/form/display.ts
    - plugins/gre/frontend/pages/GreDetailPage.tsx
  prohibited:
    - plugins/ventas/**
    - services/greenter-adapter/**
    - vendor/**
    - apps/**
    - secrets/**
    - docs/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [detalle de GRE, reenvío manual, estados de transporte]
  indirect: [ticket/CDR previos, trazabilidad de intentos]
  must_not_affect: [emisión normal, conciliación, series/correlativos, producción]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0087]
  must_compose_with: [gre]
  systemic_invariants: [sin duplicados en estados inciertos, aislamiento tenant, sin emisión en producción]
  composition_checks:
    - .venv/bin/python -m pytest plugins/gre/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de emisión
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/gre/backend/services/documents.py
```

## Traceability

- Requirement: permitir reenvío manual de guías rechazadas o con error de transporte, sin duplicar estados inciertos.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `60cd7ce`
- Deployment:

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
