# A.SPEC 0046 — Decouple sales dispatch from stock

> `risk: high` — cambia el comportamiento de despacho de ventas. Aunque es
> reversible y no incluye DDL, toca el flujo que precede a la emisión fiscal.

## WHY

La plataforma debe evolucionar hacia facturación electrónica especializada.
Hoy `plugins/ventas` importa `plugins.stock`, exige un almacén al despachar y
ejecuta `sale_out_stock`. Ocultar solamente el menú conservaría esa dependencia.

La base contiene 14 filas en `stk_ledger` y 4 en `stk_balance`. Esta A.SPEC no
las borra: conserva backend y tablas como histórico mientras impide que ventas
genere movimientos nuevos.

## WHAT

`plugins/ventas` deja de importar o invocar cualquier símbolo de
`plugins.stock`. Despachar una orden realiza únicamente la transición documental
a `DISPATCHED` y marca sus líneas como despachadas, sin consultar almacenes,
existencias, configuraciones, Kardex ni permisos de stock.

Verdad falsable: **despachar una orden de venta no crea ni consulta inventario.**

## SCOPE

- Eliminar imports y llamadas a stock de
  `plugins/ventas/backend/services/orders.py`.
- Eliminar resolución de almacén y construcción de contexto de stock de
  `plugins/ventas/backend/routers/orders.py`.
- Mantener `POST /orders/{order_id}/dispatch` y su transición a `DISPATCHED`.
- Agregar una prueba unitaria que demuestre despacho sin stock.

## OUT OF SCOPE

- Borrar `plugins/stock`, sus tablas, backend, permisos o eventos.
- Modificar las 18 filas históricas de `stk_ledger`/`stk_balance`.
- Desacoplar POS o compras de stock; son A.SPECs posteriores.
- Eliminar todavía el estado `DISPATCHED` ni `dispatched_qty`.
- Ocultar el frontend de stock (A.SPEC 0047).
- Crear notas, guías, PDF/QR, webhooks o el agregado fiscal definitivo.
- Cambiar emisión SUNAT, series, correlativos o el adapter Greenter.
- Cambiar scopes de almacén del kernel.

## CONTRACT

Precondiciones:

- `dispatch_order` exige `warehouse_id` y `StockActionContext` y llama
  `sale_out_stock` por línea.

Postcondiciones:

- `dispatch_order(db, order, user_id, reason)` no recibe almacén ni contexto de
  stock, no consulta balances y no emite movimientos; cada línea pendiente
  queda con `dispatched_qty == quantity` y la orden transiciona a `DISPATCHED`.
- El endpoint de despacho conserva path, permiso de ventas, request y response
  HTTP, pero no exige almacén ni usa permisos de stock.
- Backend, tablas y datos históricos de stock permanecen intactos.

## INVARIANTS

```yaml
invariants:
  - El path POST /orders/{order_id}/dispatch y su permiso ventas.order.manage permanecen disponibles.
  - Despachar una orden sin items sigue fallando por la regla existente de transición.
  - Una transición inválida a DISPATCHED sigue fallando.
  - Cada línea con cantidad pendiente termina con dispatched_qty igual a quantity.
  - plugins/ventas no contiene imports de plugins.stock ni llamadas a sale_out_stock.
  - El despacho no requiere current_branch_id, current_warehouse_ids ni has_warehouse_access.
  - Los archivos backend, modelos, migraciones, permisos y eventos de plugins/stock no cambian.
  - El contenido y esquema de stk_ledger y stk_balance conservan sus hashes baseline declarados.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact

python3 -m py_compile \
  plugins/ventas/backend/services/orders.py \
  plugins/ventas/backend/routers/orders.py

PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest plugins/ventas/tests/test_dispatch_without_stock.py -q

npm run typecheck

test -z "$(grep -R 'plugins\.stock\|sale_out_stock\|StockActionContext' \
  plugins/ventas/backend --include='*.py')"
test -z "$(grep -E 'current_branch_id|current_warehouse_ids|has_warehouse_access' \
  plugins/ventas/backend/routers/orders.py)"

# Baseline anterior declarada en CONTRACT: stock era requisito del despacho.
git -C plugins/ventas show HEAD:backend/services/orders.py | \
  grep -q 'sale_out_stock'
git -C plugins/ventas show HEAD:backend/routers/orders.py | \
  grep -q '_dispatch_warehouse_id'

# La firma HTTP no cambia: Request, payload y response_model permanecen.
.venv/bin/python - <<'PY'
import ast
from pathlib import Path
tree = ast.parse(Path('plugins/ventas/backend/routers/orders.py').read_text())
fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'dispatch_order')
args = {arg.arg for arg in fn.args.args}
assert {'order_id', 'request', 'payload', 'db', 'tenant_context'} <= args
decorator = next(node for node in fn.decorator_list if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'post')
response_model = next(keyword.value for keyword in decorator.keywords if keyword.arg == 'response_model')
assert isinstance(response_model, ast.Name) and response_model.id == 'SalesOrderRead'
print('DISPATCH HTTP CONTRACT UNCHANGED')
PY

test -z "$(git -C plugins/stock status --porcelain -- \
  backend frontend migrations permissions events plugin.json)"

.venv/bin/python - <<'PY'
import hashlib
import json
import os
from pathlib import Path
from sqlalchemy import create_engine, inspect, text
for raw in Path('.env').read_text().splitlines():
    if '=' in raw and not raw.lstrip().startswith('#'):
        key, value = raw.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip())
engine = create_engine(os.getenv('SYSTUTOR_DATABASE_URL', 'postgresql+psycopg://postgres:postgres@localhost:5432/librefact'))
expected = {
    'stk_ledger': (14, 'ef42a92d63512155e38bd1ffac1b4a2810cddfc2683a1a6f2ab65511c64609c8', 'a3946171af0180b6b59991815d16fcc8011d2c76b49f2bf6cd1633aea14235f8'),
    'stk_balance': (4, '01e33f9390cbed2181e62f0b9a384dfda37efd03edc3975adf0dd47a80c925f5', '0d2a40f6496ff670baaafe5ca7abf13dd9858890a6f5b395967a4816abeee174'),
}
with engine.connect() as db:
    for table, baseline in expected.items():
        rows = [dict(row._mapping) for row in db.execute(text(f'SELECT * FROM {table} ORDER BY id'))]
        content_hash = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        columns = inspect(db).get_columns(table)
        schema_hash = hashlib.sha256(json.dumps([(column['name'], str(column['type']), column['nullable']) for column in columns], separators=(',', ':')).encode()).hexdigest()
        assert (len(rows), content_hash, schema_hash) == baseline
print('STOCK HISTORY UNCHANGED')
PY
```

La prueba debe demostrar explícitamente:

1. `dispatch_order` completa cantidades pendientes y transiciona a
   `DISPATCHED` sin importar ni simular stock.
2. Una orden sin ítems no puede despacharse.
3. Una transición inválida a `DISPATCHED` sigue fallando.
4. El router conserva `POST /orders/{order_id}/dispatch` con
   `dependencies=[REQUIRE_ORDER_DISPATCH]`.

## ROLLBACK

Revertir el commit de `plugins/ventas`. No hay migración ni
cambio de datos; las tablas y 18 filas históricas nunca se modifican.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/backend/routers/orders.py
    - plugins/ventas/tests/test_dispatch_without_stock.py
  prohibited:
    - plugins/stock/backend/
    - plugins/stock/migrations/
    - plugins/stock/permissions/
    - plugins/stock/events/
    - plugins/stock/plugin.json
    - plugins/commerce/
    - plugins/pos/
    - plugins/ventas/facturacion/
    - vendor/
    - .gitmodules
    - scripts/
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - "POST /api/v1/plugins/ventas/orders/{order_id}/dispatch"
    - "Transición de orden a DISPATCHED"
  indirect:
    - "Kardex: ventas deja de producir sale_out"
  must_not_affect:
    - "Path y permiso del endpoint de despacho"
    - "Reglas de transición y dispatched_qty de la orden"
    - "Backend, tablas y datos históricos de stock"
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

Esta es una hoja de transición. A.SPEC 0047 oculta el frontend; A.SPECs
posteriores retirarán POS/compras, exportarán el histórico y eliminarán
definitivamente el plugin y tablas stock.

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/backend/services/orders.py
```

## Traceability

- Requirement: facturación y despacho documental no deben consultar, validar,
  reservar ni descontar existencias.
- owner: lucas
- approver: lucas
- Commit: (pendiente; SHA en `plugins/ventas`)
- Deployment: frontend + backend, sin DDL; reinicio de servicio y rebuild web.

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed — GENERATOR PASS; VERIFIER PASS; 4 tests
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [ ] Traceability established — falta SHA en `plugins/ventas`
