# A.SPEC 0042 — Split productos router with deterministic splitter

> `risk: high` — Cambio estructural en router de plugin de negocio; existió una
> regresión previa en el intento 0036. `approver:` humano (`lucas`).

## WHY

`plugins/productos/backend/router.py` tiene 1625 líneas y 56 rutas FastAPI en un
solo módulo. El intento manual previo (A.SPEC 0036, commit `5a3f199`) rompió el
plugin porque el nuevo `router.py` definía `app = FastAPI()` en vez de exportar
`router`. Ahora existe un splitter determinístico (`split-py`) y se requiere
ejecutarlo con verificación de equivalencia de rutas.

## WHAT

`plugins/productos/backend/router.py` queda como orquestador fino que exporta el
símbolo `router` (mismo contrato para `plugin.py`), y las 56 rutas se reparten en
`backend/endpoints/{catalog,products,pricing}.py` más
`backend/endpoints/_shared.py` para lo compartido, sin duplicar helpers ni el
bloque de imports.

## SCOPE

- Ejecutar `split-py plan` + `apply` sobre `plugins/productos/backend/router.py`
  usando `plugins/productos/backend/split-config.yaml`.
- Crear `plugins/productos/backend/endpoints/{__init__,_shared,catalog,products,pricing}.py`.
- Reducir `router.py` a orquestador que exporta `router`.
- Versionar `split-config.yaml` dentro del submodulo.

## OUT OF SCOPE

- Cambios en `services/`, `schemas.py`, `models.py`, `plugin.py`, migraciones o frontend.
- Renombrar rutas, métodos, `response_model`, `name` o dependencias.
- Reorganizar grupos distintos de catalog/products/pricing.
- Tocar otros plugins o submodulos.

## CONTRACT

Precondición: `split-py apply` endurecido (A.SPEC 0041) genera módulos
importables; `plugins/productos` apunta a `9e765b3` con router monolítico.

Postcondición: `import plugins.productos.backend.router` expone `router` con el
mismo conjunto de rutas `(método, path, name)` que antes del cambio, y todos los
módulos nuevos compilan.

## INVARIANTS

```yaml
invariants:
  - `from plugins.productos.backend.router import router` sigue funcionando.
  - El conjunto de rutas (método, path, name) es idéntico antes y después.
  - No existen helpers/constantes compartidas duplicadas entre módulos de grupo.
  - services/, schemas.py, models.py y plugin.py no se modifican.
  - No se pierde ninguna ruta ni se agrega una nueva.
  - Primer match de cada path representativo es el mismo antes y después.
```

## VERIFICATION

- `python3 -m deterministics_tools.split_py plan ... && verify ...` pasa y es determinista.
- Snapshot runtime de rutas antes/después con el `.venv` del repo:
  `len(routes) == 56` y `set((method, path, name))` idéntico.
- Primer-match equivalente para un path representativo por ruta.
- `python3 -m py_compile` de todos los módulos nuevos pasa.
- `git -C plugins/productos status --short` no muestra cambios en `services/`, `schemas.py`, `models.py`, `plugin.py`.

Resultados:

- `split-py plan`/`verify`/`apply` paso (determinista, hashes verificados).
- `router.py` 1625 -> 49 lineas; `endpoints/catalog.py` 643, `products.py` 685, `pricing.py` 291, `_shared.py` 177.
- `python3 -m py_compile` de `router.py` y `endpoints/*.py` paso.
- Import smoke: `from plugins.productos.backend.plugin import register` y `router` OK; 56 rutas.
- Snapshot runtime antes/después: set `(metodo, path, name)` identico (56/56) y 0 mismatches de primer match.
- Comparacion AST (`ast.unparse`): 64 funciones identicas, 0 body diffs; assignments identicos.
- `ruff check` sobre los archivos generados: All checks passed.
- `git -C plugins/productos diff --name-only` muestra solo `backend/router.py`; `services/`, `schemas.py`, `models.py`, `plugin.py` intactos.
- Sin duplicacion: cada helper compartido definido una sola vez.

## ROLLBACK

`git -C plugins/productos checkout 9e765b3 -- backend/router.py` y eliminar
`backend/endpoints/`; reponer el puntero del submodulo con `git checkout` del
commit anterior en el repo padre.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0042-split-productos-router.md
    - plugins/productos/backend/router.py
    - plugins/productos/backend/endpoints
    - plugins/productos/backend/split-config.yaml
  prohibited:
    - plugins/productos/backend/services
    - plugins/productos/backend/schemas.py
    - plugins/productos/backend/models.py
    - plugins/productos/backend/plugin.py
    - plugins/productos/migrations
    - plugins/productos/frontend
    - plugins/ventas
    - plugins/crm
    - plugins/stock
    - plugins/commerce
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - plugins/productos/backend/router.py
    - plugins/productos/backend/endpoints
  indirect:
    - plugins/productos/backend/plugin.py (consumidor de `router`)
    - host que registra el plugin productos
  must_not_affect:
    - contrato de rutas (método, path, name, response_model, dependencies)
    - lógica de negocio en services/
    - modelos y esquemas
    - plugin.py
    - otros plugins
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0041-harden-deterministic-splitter-apply.md
  must_compose_with: []
  systemic_invariants:
    - el plugin productos sigue registrando el mismo router
  composition_checks:
    - import smoke de plugins.productos.backend.plugin
    - equivalencia de rutas antes/después
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: un archivo por recurso con responsabilidad coherente; router como orquestador
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/productos/backend/endpoints/catalog.py
    - plugins/productos/backend/endpoints/products.py
    - plugins/productos/backend/endpoints/pricing.py
    - plugins/productos/backend/endpoints/_shared.py
```

## Traceability

- Requirement: el usuario pidió dividir router.py usando las herramientas determinísticas de ADD, sin duplicar de más.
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
