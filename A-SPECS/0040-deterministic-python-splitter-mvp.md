# A.SPEC 0040 — Implement deterministic Python splitter MVP

> `risk: normal` — Implementa herramienta nueva aislada en `ADD/deterministics-tools`; no modifica runtime.

## WHY

La especificacion del splitter ya existe. El siguiente paso es un MVP ejecutable que produzca artefactos deterministas y valide el contrato basico sin modificar codigo objetivo.

## WHAT

Implementar `split-py` MVP con comandos `plan`, `apply` y `verify`. En este MVP, `apply` valida hashes y escribe artefactos de salida sin mover simbolos; el movimiento real queda fuera de alcance.

## SCOPE

- Crear paquete Python local dentro de `ADD/deterministics-tools`.
- Implementar CLI `split-py` via `python -m deterministics_tools.split_py`.
- `plan`: leer source/config, parsear AST, recolectar simbolos top-level, calcular `source_hash` y `config_hash`, y escribir `split-plan.json` determinista.
- `apply`: validar `source_hash` y `config_hash`; rechazar planes con movimientos no soportados en MVP.
- `verify`: validar esquema minimo del plan, hashes actuales e idempotencia basica regenerando el plan.
- Agregar tests unitarios minimos.

## OUT OF SCOPE

- Mover codigo entre archivos.
- Usar LibCST para transformaciones.
- Snapshot FastAPI real.
- Scan completo de API publica en todo el repo.
- Integracion con CI o packaging publicado.

## CONTRACT

Precondicion: `ADD/deterministics-tools/SPEC.md` existe y esta commiteado.
Postcondicion: el repo interno tiene un CLI ejecutable que genera planes deterministas y falla cerrado para apply no soportado.

## INVARIANTS

```yaml
invariants:
  - No modificar codigo runtime de librefact.
  - No tocar submodulos existentes.
  - plan debe ser determinista para mismo source/config.
  - apply no debe recalcular decisiones ni modificar source en MVP.
  - verify debe fallar si cambian source_hash o config_hash.
```

## VERIFICATION

- `python3 -m deterministics_tools.split_py --help` debe pasar desde `ADD/deterministics-tools`.
- `python3 -m deterministics_tools.split_py plan <fixture> --config <fixture> --out <tmp>` debe producir JSON estable.
- `python3 -m deterministics_tools.split_py verify <tmp>` debe pasar.
- `python3 -m pytest` debe pasar, si pytest esta disponible; si no, usar `python3 -m unittest`.

Resultados:

- `python3 -m deterministics_tools.split_py --help` paso.
- `python3 -m deterministics_tools.split_py plan tests/fixtures/sample.py --config tests/fixtures/split.yaml --out /tmp/opencode/split-plan.json` paso.
- `python3 -m deterministics_tools.split_py verify /tmp/opencode/split-plan.json` paso.
- `python3 -m deterministics_tools.split_py apply /tmp/opencode/split-plan.json` paso para plan sin movimientos.
- `python3 -m unittest discover -s tests -p 'test_*.py'` paso: 2 tests.
- `python3 -m py_compile deterministics_tools/__init__.py deterministics_tools/split_py.py tests/test_split_py.py tests/fixtures/sample.py` paso.

## ROLLBACK

Revertir el commit interno de `ADD/deterministics-tools` que implemente el MVP y eliminar esta A.SPEC si se descarta.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0040-deterministic-python-splitter-mvp.md
    - ADD/deterministics-tools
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
    - submodulos existentes
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0039-deterministic-python-splitter-spec.md
  must_compose_with: []
  systemic_invariants:
    - MVP no aplica cambios estructurales destructivos
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: MVP pequeno y verificable antes de transformaciones CST
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - ADD/deterministics-tools/deterministics_tools
    - ADD/deterministics-tools/tests
```

## Traceability

- Requirement: Ejecutar el plan creando el MVP del splitter Python deterministico.
- owner: lucas
- approver: lucas
- Commit: ADD/deterministics-tools ad98b5e, 4d8eafa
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
