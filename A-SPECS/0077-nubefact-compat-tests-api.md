# A.SPEC 0077 — Verificar la retrocompatibilidad Nubefact contra la API real

> `risk: high` — Validación fiscal end-to-end sobre superficie pública y
> emisiones reales en SUNAT BETA.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La A.SPEC 0076 introduce laxitud, pero sin evidencia objetiva contra la API
real no se puede afirmar que el sistema legacy funciona. Se necesita un corpus
de payloads representativos y una suite que los ejecute contra
`POST /api/v1/{integration_uuid}` (TestClient y entorno dev), midiendo:

- ausencia de `422/500` por formato en modo `legacy_permissive`;
- misma respuesta/códigos en modo `strict` para payloads estrictos;
- idempotencia y conflictos reales;
- emisión BETA aceptada para al menos un caso generado por la API.

## WHAT

Existe una suite reproducible que:

1. corre un corpus de fixtures legacy contra la API y produce un reporte
   por caso (`200`, serie canónica resuelta, estado fiscal);
2. demuestra con `dry_run` que todos los fixtures se normalizan sin errores de
   formato;
3. prueba idempotencia (`200` en replay) y conflicto real (`409`);
4. ejecuta un E2E BETA real de boleta/factura entrando exclusivamente por la
   API pública;
5. mantiene la regresión del modo `strict`.

## SCOPE

- `plugins/nubefact_compat/tests/fixtures/legacy/*.json` con casos:
  - series `"n"`, `"985948954"`, `"-"`, `"B001"`;
  - fechas ISO, slashes, guiones;
  - booleanos vacíos, `null` en items, números con coma;
  - `cliente_tipo_de_documento` `"-"`/`""` con `00000000`;
  - claves extra (`sunat_transaction`, `guias`, `venta_al_credito`).
- `plugins/nubefact_compat/tests/test_legacy_normalization.py` (unitarias).
- `plugins/nubefact_compat/tests/test_legacy_api.py` (integración TestClient +
  SQLite, token real de prueba, `dry_run`/emisión simulada).
- `scripts/nubefact-legacy-replay.py`: corre el corpus contra una URL y token
  reales, imprime matriz por caso y falla si aparece `422` por formato.
- `scripts/nubefact-public-api-e2e.py` se reutiliza/extiende para un caso
  `legacy_permissive` con serie externa rara y verificación de CDR aceptado.
- Reporte en `artifacts/nubefact-legacy-<timestamp>/report.json` y resumen
  legible.

## OUT OF SCOPE

- Cambiar reglas de laxitud (eso es 0076).
- Probar SUNAT PRODUCTION.
- Certificación formal de Nubefact ni paridad total de campos no documentados.
- Tests con mocks que sustituyan el E2E real.

## CONTRACT

- El corpus completo, en `legacy_permissive`, no produce `422` por
  serie/fecha/booleano/items.
- `strict` con fixtures estrictos produce exactamente los mismos códigos que
  antes.
- Replay del mismo payload → `200`; contenido distinto con misma identidad →
  `409`.
- `dry_run` no crea `FiscalEmission` ni llama al adapter.
- El E2E real entra por la ruta pública, obtiene `aceptada_por_sunat=true` y
  deja CDR/artefactos persistentes.
- El reporte declara por caso: input, perfil, serie externa, serie canónica,
  HTTP, resultado fiscal y motivo si falla.

## INVARIANTS

```yaml
invariants:
  - La suite no modifica configuración de producción.
  - El E2E real usa únicamente SUNAT BETA.
  - Los fixtures no contienen secretos reales ni tokens productivos.
  - No se relajan validaciones de 0076 para hacer pasar tests.
  - Las suites existentes de nubefact_compat y adapter siguen verdes.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/nubefact_compat/tests/test_legacy_api.py -q
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q -k strict
.venv/bin/python scripts/nubefact-legacy-replay.py \
  --base-url "$NUBEFACT_BASE_URL" \
  --integration "$NUBEFACT_INTEGRATION_UUID" \
  --token "$NUBEFACT_TOKEN" \
  --mode dry-run --expect-no-format-errors
.venv/bin/python scripts/nubefact-public-api-e2e.py --environment BETA --require-accepted --profile legacy_permissive
```

## ROLLBACK

- La suite y los scripts son aditivos: eliminarlos revierte la verificación sin
  tocar runtime.
- El E2E BETA genera documentos fiscales reales de prueba; se documentan sus
  identidades para anulación/compensación según el flujo existente.
- No hay migración de datos en esta A.SPEC.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0077-nubefact-compat-tests-api.md
    - A-SPECS/INDEX.md
    - plugins/nubefact_compat/tests/**
    - scripts/nubefact-legacy-replay.py
    - scripts/nubefact-public-api-e2e.py
    - artifacts/nubefact-legacy-*
  prohibited:
    - plugins/nubefact_compat/backend/**
    - services/greenter-adapter/**
    - plugins/ventas/**
    - plugins/stock/**
    - vendor/systutor-core/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [suite de pruebas Nubefact, fixtures legacy, script de replay, E2E BETA]
  indirect: [documentos fiscales de prueba en BETA, reportes en artifacts]
  must_not_affect: [runtime de producción, reglas de 0076, emisiones reales de clientes]
```

## Composition

```yaml
composition:
  requires_aspecs: [0076]
  must_compose_with: [nubefact_compat]
  systemic_invariants: [SUNAT BETA únicamente, sin secretos en fixtures]
  composition_checks:
    - .venv/bin/python scripts/nubefact-legacy-replay.py --mode dry-run --expect-no-format-errors
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: fixtures declarativos y aserciones por caso
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/nubefact_compat/tests/fixtures/legacy/
    - plugins/nubefact_compat/tests/test_legacy_api.py
```

## Traceability

- Requirement: evidencia objetiva de retrocompatibilidad contra la API real
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit:
- Deployment:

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
