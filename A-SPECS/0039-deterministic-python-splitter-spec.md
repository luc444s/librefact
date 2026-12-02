# A.SPEC 0039 — Specify deterministic Python splitter

> `risk: normal` — Define contrato de herramienta de refactor estructural; no modifica codigo runtime.

## WHY

El split manual de archivos Python grandes puede introducir regresiones por imports faltantes, side effects movidos, API publica rota o rutas FastAPI perdidas. Se requiere especificar una herramienta deterministica antes de implementarla.

## WHAT

Definir el contrato del splitter Python deterministico en `ADD/deterministics-tools`, incluyendo fases, artefactos, reglas de movimiento, gates de validacion e idempotencia.

## SCOPE

- Crear especificacion inicial del splitter en `ADD/deterministics-tools/SPEC.md`.
- Documentar CLI objetivo: `analyze`, `plan`, `apply`, `verify`.
- Documentar formato minimo de `split-plan.json`.
- Documentar reglas deterministicas para dependencias, API publica, side effects y `common.py`.
- Documentar gates de validacion obligatorios.

## OUT OF SCOPE

- Implementar el splitter.
- Modificar archivos Python existentes.
- Crear configuraciones especificas para `plugins/productos`.
- Publicar paquete o configurar CI.

## CONTRACT

Precondicion: existe `ADD/deterministics-tools` como repo Git interno.

Postcondicion: existe una especificacion versionada dentro de ese repo que permite implementar el splitter sin ambiguedad operacional.

## INVARIANTS

```yaml
invariants:
  - No modificar codigo runtime de librefact.
  - No tocar submodulos existentes.
  - La especificacion debe separar analisis, plan, apply y verificacion.
  - La misma entrada mas config mas version del splitter debe producir el mismo plan.
  - apply no debe recalcular decisiones; solo ejecutar un plan con source_hash verificado.
```

## VERIFICATION

- `test -f ADD/deterministics-tools/SPEC.md` debe pasar.
- `git -C ADD/deterministics-tools status --short --branch` debe mostrar `SPEC.md` como cambio local o commiteado.
- La especificacion debe mencionar: `source_hash`, `consumer_groups`, side effects pinned, public API compatibility, FastAPI route snapshot e idempotencia.

Resultados:

- `test -f ADD/deterministics-tools/SPEC.md` paso.
- `git -C ADD/deterministics-tools status --short --branch` reporta `?? SPEC.md`.
- `SPEC.md` contiene `source_hash`, `consumer_groups`, `SIDE_EFFECT`, public API compatibility, FastAPI route snapshot e idempotencia.

## ROLLBACK

Eliminar `A-SPECS/0039-deterministic-python-splitter-spec.md` y `ADD/deterministics-tools/SPEC.md` si se descarta la especificacion.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0039-deterministic-python-splitter-spec.md
    - ADD/deterministics-tools/SPEC.md
  prohibited:
    - apps
    - plugins
    - services
    - vendor
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - ADD/deterministics-tools
  indirect: []
  must_not_affect:
    - runtime de librefact
    - repos de plugins
    - submodulos existentes
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0038-deterministics-tools-repo.md
  must_compose_with: []
  systemic_invariants:
    - splitter deterministico debe ser auditable antes de modificar archivos
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: especificar antes de implementar
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - ADD/deterministics-tools
```

## Traceability

- Requirement: Crear la spec para el splitter Python deterministico.
- owner: lucas
- approver: lucas
- Commit: ADD/deterministics-tools 80ee564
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
