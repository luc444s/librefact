# A.SPEC 0085 — Respetar series y correlativos del ERP con creación automática segura

> `risk: high` — Superficie fiscal pública: resolución de series, correlativos,
> idempotencia y concurrencia. Requiere aprobación humana.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La resolución actual de series Nubefact sustituye silenciosamente una serie
explícita no configurada por la default del tenant (por ejemplo `F005` →
`F001`), y en GRE el correlativo del cliente se ignora: `_reserve_number` usa
`next_number` de la serie. Eso rompe la numeración del ERP del cliente, impide
que cada serie tenga su propio correlativo y puede emitir comprobantes con un
número distinto al enviado.

Se necesita respetar la serie y el correlativo explícitos, crear la serie
faltante cuando sea válida, rechazar series inválidas o inactivas, y mantener
unicidad/idempotencia bajo concurrencia sin sustituir series.

## WHAT

1. `series.resolve` conserva su firma y cambia su política:
   - sin serie explícita → usa la default activa; si no existe, error;
   - alias configurado → usa su canónica; si la canónica no existe o está
     inactiva, error;
   - serie explícita válida y activa → se usa tal cual;
   - serie explícita válida inexistente → se crea automáticamente para el
     tenant (y RUC/entorno en GRE) y tipo de comprobante;
   - serie explícita existente pero inactiva → error;
   - serie explícita con formato inválido → error.
2. Formatos válidos:
   - `FACTURA`: `^F[0-9]{3}$`
   - `BOLETA`: `^B[0-9]{3}$`
   - `NOTA_CREDITO` / `NOTA_DEBITO`: `^[FB][0-9]{3}$`
   - GRE `09`: `^T[0-9]{3}$`
   - GRE `31`: `^V[0-9]{3}$`
3. La creación automática es idempotente y segura ante concurrencia:
   advisory lock por tenant/tipo/serie en PostgreSQL, relectura dentro del lock
   y unique index en base de datos. Nunca reactiva una serie inactiva.
4. Correlativos:
   - facturas/boletas/notas usan el `numero` enviado y avanzan `next_number` de
     forma monótona bajo lock de la fila de serie;
   - GRE usa el `numero` enviado mediante `create_document(number=...)`, avanza
     `next_number` de forma monótona y rechaza un correlativo ya usado por otra
     identidad con `409`;
   - cada serie mantiene su propio `next_number` independiente;
   - un conflicto de identidad canónica ya no renumera ni reutiliza el
     comprobante existente: responde `409`.
5. La respuesta Nubefact mantiene `serie` canónica y `serie_externa` externa.
   No hay sustitución silenciosa de series.

## SCOPE

- `plugins/nubefact_compat/backend/services/series.py`.
- `plugins/nubefact_compat/backend/services/orchestrator.py` (conflicto
  canónico y número GRE explícito).
- `plugins/nubefact_compat/backend/services/order_bridge.py` (lock de serie).
- `plugins/gre/backend/services/documents.py` (número explícito opcional).
- Migración `plugins/configuracion/migrations/0009_unique_document_series.py`.
- Tests de series, legacy API y GRE afectados.

## OUT OF SCOPE

- Cambiar autenticación, tokens, credenciales o endpoints.
- Cambiar reglas SUNAT/UBL, mappers o validadores XSL.
- Cambiar la UI de configuración.
- Reactivar series inactivas automáticamente.
- Reasignar correlativos existentes o renumerar documentos históricos.
- Emitir en producción.

## CONTRACT

- `resolve(..., external_series="F005")` con `F005` inexistente y válida:
  crea `F005` para el tenant/tipo y devuelve `"F005"`.
- Una segunda resolución de `F005` no crea otra fila ni cambia su
  `next_number`.
- `resolve(..., external_series="F005")` con `F005` inactiva → error.
- `resolve(..., external_series="F0001")` → error de formato (5 caracteres).
- `resolve(..., external_series="")` → default activa o error.
- Alias `LEGACY → F002`: se devuelve `F002`; si `F002` está inactiva → error.
- Emisión de factura `F005-123`: se emite `F005-123` y `F005.next_number`
  queda ≥ 124.
- Emisión GRE `T005-88`: se emite `T005-88` y `T005.next_number` queda ≥ 89.
- Misma identidad externa reintentada → replay del resultado persistido.
- Misma serie/número canónicos con otra identidad externa → `409`, sin
  renumerar.
- Dos creaciones concurrentes de la misma serie producen una sola fila.

## INVARIANTS

```yaml
invariants:
  - Nunca se sustituye una serie explícita por la default.
  - Nunca se renumera un comprobante ya reservado.
  - La identidad externa (tenant, ambiente, tipo, serie externa, número) conserva su semántica de idempotencia.
  - Cada serie mantiene un next_number independiente y monótono.
  - Series inactivas no se reactivan ni se usan.
  - Sandbox y producción siguen aislados por entorno y RUC.
  - No se exponen ni registran secretos.
  - El comprobante emitido conserva serie y número explícitos del cliente.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/gre/tests -q
.venv/bin/python -m pytest plugins/configuracion/tests -q
.venv/bin/python -m compileall -q plugins/nubefact_compat/backend plugins/gre/backend plugins/configuracion/migrations
```

Resultado esperado: suites verdes, creación automática idempotente, correlativos
explícitos respetados y conflictos devueltos como `409`.

## ROLLBACK

- Revertir el commit restaura la resolución previa (fallback a default y
  renumeración) y el comportamiento de `_reserve_number`.
- La migración `0009` es reversible con su `downgrade` (elimina solo el índice
  único); no elimina filas ni series creadas.
- Las series auto-creadas son datos de configuración: pueden desactivarse sin
  renumerar documentos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0085-series-correlativos-erp.md
    - A-SPECS/INDEX.md
    - plugins/nubefact_compat/backend/services/series.py
    - plugins/nubefact_compat/backend/services/orchestrator.py
    - plugins/nubefact_compat/backend/services/order_bridge.py
    - plugins/nubefact_compat/tests/test_series_resolution.py
    - plugins/nubefact_compat/tests/test_legacy_api.py
    - plugins/gre/backend/services/documents.py
    - plugins/gre/tests/test_gre_emission.py
    - plugins/configuracion/migrations/0009_unique_document_series.py
  prohibited:
    - plugins/configuracion/backend/**
    - plugins/gre/backend/services/series.py
    - services/greenter-adapter/**
    - vendor/**
    - apps/**
    - secrets/**
    - docs/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [resolución de series Nubefact, creación automática, correlativos de facturas/boletas/notas y GRE, conflictos 409]
  indirect: [idempotencia externa, emisión fiscal, auditoría]
  must_not_affect: [autenticación, credenciales, reglas SUNAT/UBL, entorno fiscal, aislamiento sandbox/producción, documentos históricos]
```

## Composition

```yaml
composition:
  requires_aspecs: [0071, 0073, 0076, 0080]
  must_compose_with: [gre, nubefact_compat, ventas.facturacion]
  systemic_invariants: [identidad fiscal única, serie SUNAT válida, una sola cola fiscal]
  composition_checks:
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests plugins/gre/tests plugins/configuracion/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de series
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/nubefact_compat/backend/services/series.py
    - plugins/nubefact_compat/backend/services/orchestrator.py
```

## Traceability

- Requirement: respetar series y correlativos del ERP, crear series válidas faltantes, rechazar inválidas/inactivas y garantizar unicidad e idempotencia concurrente.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `2a4cba9`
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
