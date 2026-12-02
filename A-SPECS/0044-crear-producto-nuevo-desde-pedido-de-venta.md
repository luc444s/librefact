# A.SPEC 0044 — Add an ad-hoc product from the sales order item dialog

> `risk: low` — cambio reversible en un archivo de frontend, un modelo, un
> schema, un service, un mapper, un reporte y una migración aditiva. No toca
> auth, tenancy ni finanzas; la migración es `ADD COLUMN` no destructiva.

## WHY

El diálogo «Agregar producto» de `OrdersPanel` solo permite elegir un
`product_id` del catálogo. Si el tenant solo tiene ferreterías y se quiere
facturar «pan», no hay forma de agregar la línea. Crear un producto real en
`productos` no es aceptable: esta aplicación es *facturación first*, no un
sistema de control de stock, y depender de permisos de catálogo o de una línea
y unidad existentes rompe el flujo cuando el catálogo está vacío.

## WHAT

Al buscar un producto que no existe, el combobox ofrece **«Agregar «pan» como
producto nuevo»** (clic o Enter). La línea se guarda con un `product_id`
sintético y un `description` libre; el mapper SUNAT usa esa descripción cuando
no hay fila en `prod_products`. No se escribe en el catálogo, no se crea stock
y no se pide ningún permiso nuevo.

## SCOPE

- `plugins/ventas/frontend/pages/sales/OrdersPanel.tsx`: opción de creación
  desde la búsqueda sin resultados; `description` en el item del draft.
- `plugins/ventas/frontend/types.ts`: `description?` en `SalesOrderItemPayload`.
- `plugins/ventas/backend/models.py`: columna `description` en `SalesOrderItem`.
- `plugins/ventas/backend/schemas/orders.py`: `description` en create/read.
- `plugins/ventas/backend/services/orders.py`: persistir `description` en
  create y update.
- `plugins/ventas/migrations/0011_sales_order_item_description.py`: ADD COLUMN.
- `plugins/ventas/facturacion/backend/services/sales_mapper.py`: fallback de
  descripción cuando el producto no existe.
- `plugins/ventas/backend/services/reports.py`: `COALESCE(i.description, p.name)`
  para que el reporte no muestre `null`.

## OUT OF SCOPE

- Escritura en `plugins/productos` (ni producto ni precio nuevos).
- `plugins/stock`: ningún movimiento, reserva ni Validación de almacén.
- Cotizaciones (`NuevaCotizacionDialog`, `CotizacionItemForm`).
- Cambios en `FiscalEmission`, series ni envío al adapter greenter.
- Cambios en `vendor/` ni en `package.json`.

## CONTRACT

**Precondición:** buscar «pan» en el combobox de ítems no devuelve opciones y
Guardar queda deshabilitado.

**Postcondición:** la búsqueda ofrece «Agregar «pan» como producto nuevo»; al
elegirla, el combobox muestra «pan» como selección, Guardar se habilita con
precio unitario, y la orden se crea con una línea cuyo `description` es «pan».
La emisión SUNAT describe la línea como «pan», no como «Producto».

**Verdad nueva:** *se puede facturar un producto ausente del catálogo sin
crearlo en el catálogo y sin inventario.*

## INVARIANTS

```yaml
invariants:
  - Si la búsqueda coincide con un producto existente, el flujo es el original: Combobox + applyProductPrice, sin description nueva.
  - Editar un item existente conserva su product_id y su description originales.
  - El payload enviado al backend conserva quantity, unit_price, line_total y tax_rate; solo se agrega description como campo opcional.
  - El product_id sintético cabe en VARCHAR(36) y no colisiona con un producto real del tenant.
  - _get_product_details conserva su resultado actual cuando la fila de prod_products existe (nombre, sku y códigos fiscales intactos).
  - Cuando no existe la fila, el nombre por defecto sigue siendo "Producto" si no hay description.
  - Ninguna ruta de stock es invocada por este cambio.
  - La migración es aditiva: ADD COLUMN IF NOT EXISTS y downgrade DROP COLUMN IF EXISTS.
  - No se escribe en prod_products ni en prod_prices.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
python3 -m py_compile \
  plugins/ventas/backend/models.py \
  plugins/ventas/backend/schemas/orders.py \
  plugins/ventas/backend/services/orders.py \
  plugins/ventas/backend/services/reports.py \
  plugins/ventas/facturacion/backend/services/sales_mapper.py \
  plugins/ventas/migrations/0011_sales_order_item_description.py
.venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_sales_mapper.py -q
npm run typecheck
```

Criterio: compilación limpia, tests del mapper en verde (incluido el caso sin
producto con description) y `tsc --noEmit` sin errores.

## ROLLBACK

Reversible: `git -C plugins/ventas checkout -- .` y ejecutar el downgrade de la
migración 0011 (`DROP COLUMN IF EXISTS description`). No hay datos que
compensar fuera de esa columna.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/frontend/pages/sales/OrdersPanel.tsx
    - plugins/ventas/frontend/types.ts
    - plugins/ventas/backend/models.py
    - plugins/ventas/backend/schemas/orders.py
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/backend/services/reports.py
    - plugins/ventas/facturacion/backend/services/sales_mapper.py
    - plugins/ventas/migrations/0011_sales_order_item_description.py
    - plugins/ventas/facturacion/tests/test_sales_mapper.py
  prohibited:
    - plugins/productos/
    - plugins/stock/
    - vendor/
    - package.json
    - .gitmodules
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - "Diálogo de items de OrdersPanel y createForm.items"
    - "Columna description de ventas_order_items"
    - "Descripción de línea en el payload enviado a greenter"
  indirect:
    - "Reporte de ventas (nombre de producto por línea)"
    - "Edición de orden existente (reescritura de items)"
  must_not_affect:
    - "Flujo con producto existente del catálogo"
    - "Edición de items existentes"
    - "Forma del payload de createOrder (quantity/unit_price/line_total/tax_rate)"
    - "Códigos fiscales y nombres de productos reales en SUNAT"
    - "Stock: ningún movimiento ni validación nueva"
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

- Requirement: agregar un producto no existente desde la búsqueda del diálogo de items de una orden de venta, sin catálogo ni stock.
- owner: lucas
- approver: lucas
- Commit: (pendiente)
- Deployment: migración 0011 aditiva + frontend.

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed — py_compile OK; 4 tests del mapper en verde; `npm run typecheck` sin errores
- [x] Rollback honest
- [x] No unrelated changes
- [x] Structural constraints respected
- [ ] Traceability established — falta el SHA del commit en `plugins/ventas`
