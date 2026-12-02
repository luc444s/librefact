# A.SPEC 0047 — Hide the stock frontend

> `risk: low` — cambio reversible en un único entrypoint frontend; no toca
> backend, datos, permisos ni migraciones.

## WHY

La plataforma se presenta como facturación electrónica. El plugin stock aún
publica pantallas de balance, Kardex, ajustes, transferencias y configuración,
aunque esos flujos no deben formar parte del producto visible.

## WHAT

El registro frontend del plugin stock conserva su identidad pero registra cero
rutas, cero entradas de navegación y cero widgets.

Verdad falsable: **el runtime frontend no expone ninguna pantalla de stock.**

## SCOPE

- Simplificar `plugins/stock/frontend/register.ts` a un registro vacío.

## OUT OF SCOPE

- Backend, API, modelos, tablas, permisos, eventos y migraciones de stock.
- Desacoplar ventas (A.SPEC 0046), POS o compras.
- Borrar componentes frontend; quedan temporalmente inaccesibles hasta la
  eliminación definitiva del plugin.

## CONTRACT

Precondición: el registro publica seis rutas y una entrada de navegación.

Postcondición: `registerPlugin` devuelve `pluginId: "stock"` y arreglos vacíos
para `routes`, `navigation` y `widgets`, sin importar páginas ni componentes.

## INVARIANTS

```yaml
invariants:
  - La exportación pública registerPlugin y el pluginId stock permanecen.
  - El archivo no importa páginas, modales, React ni router.
  - El registro contiene cero rutas, cero navegación y cero widgets.
  - Backend, plugin.json, permisos, eventos, migraciones y datos de stock no cambian.
  - Los registros frontend de otros plugins no cambian.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
npm run typecheck
grep -q 'pluginId: "stock"' plugins/stock/frontend/register.ts
grep -q '^export function registerPlugin' plugins/stock/frontend/register.ts
grep -q 'routes: \[\]' plugins/stock/frontend/register.ts
grep -q 'navigation: \[\]' plugins/stock/frontend/register.ts
grep -q 'widgets: \[\]' plugins/stock/frontend/register.ts
test -z "$(grep -E 'react|useParams|Modal|Page' plugins/stock/frontend/register.ts)"
test -z "$(git -C plugins/stock status --porcelain -- backend migrations permissions events plugin.json)"
test "$(git -C plugins/stock status --porcelain -- frontend | wc -l)" -eq 1

# Baseline anterior declarada en CONTRACT: 6 rutas y 1 entrada de navegación.
test "$(git -C plugins/stock show HEAD:frontend/register.ts | grep -c 'path: "stock')" -eq 6
test "$(git -C plugins/stock show HEAD:frontend/register.ts | grep -c 'to:.*stock')" -eq 1

# Ningún registro frontend de otro plugin cambia.
test -z "$(git -C plugins/ventas status --porcelain -- frontend/register.ts)"
test -z "$(git -C plugins/productos status --porcelain -- frontend/register.tsx)"
test -z "$(git -C plugins/crm status --porcelain -- frontend/register.tsx)"
test -z "$(git -C plugins/commerce status --porcelain -- frontend/register.ts)"
test -z "$(git status --porcelain -- plugins/configuracion/frontend/register.tsx plugins/pos/frontend/register.tsx)"
```

## ROLLBACK

Revertir el commit de `plugins/stock`. No hay DDL ni cambios de datos.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/stock/frontend/register.ts
  prohibited:
    - plugins/stock/backend/
    - plugins/stock/migrations/
    - plugins/stock/permissions/
    - plugins/stock/events/
    - plugins/stock/plugin.json
    - plugins/ventas/
    - plugins/commerce/
    - plugins/pos/
    - apps/web/
    - vendor/
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - "Rutas y navegación frontend del plugin stock"
  indirect:
    - "Deep links /app/stock* dejan de resolverse"
  must_not_affect:
    - "Export registerPlugin e identidad pluginId stock"
    - "Backend, tablas y datos históricos de stock"
    - "Registros frontend de otros plugins"
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: []
```

## Traceability

- Requirement: ocultar completamente la gestión de inventario del frontend.
- owner: lucas
- approver: lucas
- Commit: (pendiente; SHA en `plugins/stock`)
- Deployment: rebuild frontend, sin DDL.

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed — GENERATOR PASS; VERIFIER PASS; typecheck limpio
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [ ] Traceability established — falta SHA en `plugins/stock`
