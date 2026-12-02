# A.SPEC 0041 — Harden deterministic splitter apply

> `risk: normal` — Cambio acotado a `ADD/deterministics-tools`; no toca runtime de librefact.

## WHY

La fase `apply` del splitter determinístico (`ADD/deterministics-tools`) genera
código inválido: `_shared.py` referencia nombres sin importarlos, los endpoints
importan de un módulo inexistente (`backend._shared`), y cada endpoint duplica el
bloque completo de imports del origen. El `plan` es correcto, pero `apply` no es
usable para dividir un router real.

## WHAT

`split-py apply` para `strategy: fastapi_router` con `dedup: true` produce módulos
Python importables, con imports mínimos y sin duplicar lógica compartida:
`_shared.py` (router, constantes y helpers usados por >1 grupo), un módulo por
grupo (solo imports que usa) y un `router.py` fino que re-exporta `router`.

## SCOPE

- Reescribir la generación de `_shared.py`, módulos de grupo y orquestador en
  `ADD/deterministics-tools/deterministics_tools/split_py.py`.
- Resolver cierre de dependencias de imports (imports requeridos por helpers y
  constantes compartidas).
- Filtrar imports por nombre realmente usado (sin arrastrar el bloque completo).
- Emitir `router.py` fino que preserva el símbolo público `router`.
- Agregar tests que verifiquen compilación e imports de la salida generada.

## OUT OF SCOPE

- Cambiar el formato de `split-plan.json` o la fase `plan` (debe seguir determinista).
- Soporte de estrategias distintas de `fastapi_router`.
- Mover lógica de negocio o reescribir cuerpos de funciones.
- Aplicar el split a `plugins/productos` (eso es A.SPEC 0042).

## CONTRACT

Precondición: `split-py plan` produce un plan válido con `dedup: true` para un
router FastAPI real.

Postcondición: `split-py apply <plan>` escribe módulos que compilan
(`py_compile`) e importan (`import smoke`) y cuyo conjunto de rutas FastAPI
coincide con el del router original.

## INVARIANTS

```yaml
invariants:
  - `plan`/`verify` siguen siendo deterministas ante mismo source+config.
  - apply sigue fallando si source_hash o config_hash no coinciden.
  - la salida generada no duplica definiciones de helpers/constantes entre módulos.
  - el módulo orquestador exporta `router`.
  - ningún cuerpo de endpoint cambia su lógica.
```

## VERIFICATION

- `python3 -m unittest discover -s tests -p 'test_*.py'` pasa (incluye tests nuevos).
- `python3 -m deterministics_tools.split_py apply <plan sandbox>` sobre una copia
  aislada de `plugins/productos` y luego `python3 -m py_compile` de los módulos
  generados pasa.
- Import smoke en copia sandbox con el entorno del repo: importar
  `plugins.productos.backend.router` y confirmar 56 rutas.
- Snapshot de rutas antes/después igual (método, path, nombre).

Resultados:

- `python3 -m unittest discover -s tests -p 'test_*.py'` -> 5 tests OK.
- `split-py plan`/`verify`/`apply` sobre copia aislada de `plugins/productos` paso.
- `py_compile` de `router.py` + `endpoints/*.py` generados paso.
- Import smoke en copia sandbox: `plugins.productos.backend.router` expone 56 rutas.
- Snapshot de rutas antes/después: set `(metodo, path, name)` identico y 0 mismatches de primer match.
- Los helpers compartidos (`_run_mutation`, `_run_sync_readonly`, etc.) se definen una sola vez en `_shared.py`; `_serialize_named` y `_run_delete` una sola vez en su grupo.
- Nota: el `apply` emite imports seccionados y ordenados; una pasada final de `ruff check --fix` en el repo destino ajusta detalles de isort. El plan sigue siendo determinista.

## ROLLBACK

Revertir el commit interno de `ADD/deterministics-tools` que endurece `apply` y
eliminar esta A.SPEC si se descarta.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0041-harden-deterministic-splitter-apply.md
    - ADD/deterministics-tools
  prohibited:
    - plugins
    - apps
    - services
    - vendor
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - ADD/deterministics-tools/deterministics_tools/split_py.py
    - ADD/deterministics-tools/tests
  indirect:
    - A.SPEC 0042 (split de productos) depende de esta salida
  must_not_affect:
    - runtime de librefact
    - contrato de split-plan.json (plan/verify)
    - submodulos existentes
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0040-deterministic-python-splitter-mvp.md
  must_compose_with: []
  systemic_invariants:
    - apply no recalcula decisiones; solo ejecuta el plan con hashes verificados
  composition_checks:
    - split-plan.json existente sigue pasando verify tras el cambio
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: apply determinístico que emite módulos importables y sin duplicar lógica compartida
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - ADD/deterministics-tools/deterministics_tools
    - ADD/deterministics-tools/tests
```

## Traceability

- Requirement: el destino real del split (productos) exige que apply emita código válido; el MVP no lo hacía.
- owner: lucas
- approver: lucas
- Commit:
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
- [ ] Traceability established
