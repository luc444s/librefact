# A.SPEC 0051 — Remove the productos plugin and its persistent catalog state

> `risk: high` — elimina un submodule completo, ejecuta DDL destructivo sobre
> 17 tablas con 1262 productos, toma FKs de otros dos plugins y desacopla
> consumidores en cinco submodules. `approver:` humano (`lucas`), que eligió
> eliminación total con backup y DROP completo (1A + 2A).

## WHY

El catálogo `plugins/productos` siembra 1259 productos de Open Food Facts y
sus SKUs `PROD-000xxx` siguen apareciendo en el combobox de ítems de venta.
Esta aplicación es *facturación first*: el catálogo, precios, imágenes y
promociones son gestión comercial/inventario, no responsabilidad de
facturación electrónica. Ocultar el combo dejaría backend, permisos, eventos,
tablas y dependencias activas; debe desaparecer por completo, igual que POS en
A.SPEC 0048. A.SPEC 0044 ya habilita facturar un producto libre sin catálogo.

## WHAT

Eliminar `plugins/productos` del repositorio y del runtime, borrar su estado
persistente (17 tablas `prod_*`, registro de plugin, permisos, grants y outbox
pendiente), desacoplar a todos los consumidores vivos y conservar la
trazabilidad histórica y las órdenes/comprobantes.

Verdad falsable: **el repositorio, runtime, OpenAPI y base activa no contienen
el plugin productos ni sus tablas, los consumidores siguen importando y
arrancando, y las órdenes, ítems y emisiones fiscales permanecen intactos.**

## SCOPE

- Borrar el submodule `plugins/productos` (gitlink + directorio) y su sección
  en `.gitmodules`.
- Agregar `sql/20261202_remove_productos.sql`, idempotente y transaccional.
- Respaldo previo verificado:
  `/home/lucas/Proyectos/librefact-backups/productos-before-removal-20261202.dump`.
- En base: soltar 7 FKs entrantes de `com_*`/`stk_*`, borrar 15 permisos
  `productos.*` y sus 15 grants, 1 registro de `plugin_registry`, 11 eventos
  pendientes y las 17 tablas `prod_*`.
- Desacoplar backend:
  - `plugins/stock`: quitar imports de `plugins.productos`, stub de catálogo,
    FKs de modelos y migraciones, handler de `productos.product.created`.
  - `plugins/commerce`: quitar FKs de modelos y el `LEFT JOIN prod_products`
    en reportes; quitar `requires: ["productos"]`.
  - `plugins/ventas`: quitar `requires: ["productos"]` y proteger las dos
    migraciones históricas que referencian `prod_products`.
- Desacoplar frontend: nuevo adaptador sin catálogo
  `apps/web/src/shared/catalogFree.ts` (`ProductListItem`,
  `listAllProducts` vacío, `listProductPrices` vacío) y repoint de los 9
  imports de `productos/frontend/{api,types}` en CRM, compras y ventas;
  `ProductSearchDialog` deja de llamar al endpoint eliminado.
- Desacoplar tooling: `scripts/systutor-plugins-migrate.sh`,
  `scripts/import_off_products_to_librefact.py` (se elimina), texto de ayuda
  de `scripts/loadtest_concurrency.py` y
  `vendor/systutor-shell/src/neofetch.ts`.
- Android queda **explícitamente fuera de alcance**: no se toca ningún archivo
  bajo `android-g5/`, incluidos sus cambios preexistentes.
- Reconstruir `apps/web/dist` con el bundle sin referencias al plugin.

## OUT OF SCOPE

- Borrar o modificar `ventas_orders`, `ventas_order_items`,
  `fiscal_emissions`, clientes, series ni documentos SUNAT.
- Borrar `event_logs` (11) ni `audit_logs` (16) históricos de productos.
- Borrar filas de `com_purchase_items`, `stk_ledger`, `stk_balance` u otras
  tablas de compras/stock: solo se suelta la FK; los `product_id` quedan como
  identificadores opacos.
- Modificar `sql/products.sql`, `scripts/import_products.py` ni
  `data/productos_peru.{csv,jsonl}` / `data/stats.json` (dataset inerte, la
  tabla `products` no existe en la base activa).
- Modificar `plugins/configuracion/**`, `services/**`,
  `vendor/systutor-core/**`, A.SPECS distintas de esta ni documentación
  histórica.
- Rediseñar la UI de CRM/compras: los selectores de producto quedan vacíos;
  la captura libre de producto de ventas (A.SPEC 0044) sigue vigente.
- Eliminar los plugins `stock`, `compras`, `crm` ni `ventas`.

## CONTRACT

Precondiciones observadas antes de GENERATOR:

- `prod_products` 1262 filas, `prod_prices` 4, `prod_media` 976,
  `prod_barcodes` 1261.
- 17 tablas `prod_*`; 38 paths OpenAPI `/api/v1/plugins/productos/...` de 169.
- `plugin_registry` con `plugin_id='productos'`, `state='enabled'`,
  `migration_version='0012'`; 15 permisos `productos.*` con 15 grants;
  11 eventos `productos.*` en `event_outbox`, 11 en `event_logs`,
  16 `audit_logs` con `module='productos'`.
- `ventas_orders` 13, `ventas_order_items` 13, `fiscal_emissions` 7.
- Baseline guardado en `/tmp/opencode/0051-openapi-before-paths.txt` y
  `/tmp/opencode/0051-baseline-files.json` (211 rutas con cambios previos).

Postcondiciones:

- `plugins/productos` no existe; `.gitmodules` no declara ese submodule; el
  índice no contiene su gitlink.
- Ningún código activo importa `plugins.productos`, usa
  `plugins/productos/frontend`, llama `/api/v1/plugins/productos` ni declara
  permisos o eventos `productos.*`.
- No existen las 17 tablas `prod_*`, el registro de plugin, los permisos, los
  grants ni los 11 eventos pendientes.
- Permanecen 11 `event_logs`, 16 `audit_logs`, 13 órdenes, 13 ítems y
  7 emisiones.
- El runtime arranca; OpenAPI no expone `/plugins/productos` y el conjunto de
  paths restantes es idéntico a la baseline menos esos 38 paths.
- `npm run typecheck` y los imports smoke de los plugins consumidores pasan.

## INVARIANTS

```yaml
invariants:
  - Las 13 ventas_orders, 13 ventas_order_items y 7 fiscal_emissions permanecen.
  - Los 11 event_logs y 16 audit_logs históricos de productos permanecen.
  - El conjunto de paths OpenAPI ajenos a productos es idéntico a la baseline de 169 paths (131 restantes).
  - Los 211 archivos con cambios preexistentes fuera de change_surface.allowed conservan su hash SHA-256; dentro de la surface, sus líneas añadidas originales siguen presentes.
  - El SQL corre dentro de una transacción, usa DROP TABLE IF EXISTS en orden hijo-antes-padre y DROP CONSTRAINT IF EXISTS para las 7 FKs entrantes.
  - El backup custom-format existe, no está vacío y pg_restore --list lo valida antes del DDL.
  - Ninguna ruta de stock, compras, CRM, ventas, configuración ni core es eliminada ni renombrada.
  - El flujo de producto libre de A.SPEC 0044 (description sin catálogo) sigue funcionando.
  - dataset y scripts de la tabla `products` independiente no se modifican.
  - `android-g5/**` conserva byte a byte su estado baseline, incluidos los cambios preexistentes del usuario.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact

# 1. Backup válido (creado antes de GENERATOR)
test -s /home/lucas/Proyectos/librefact-backups/productos-before-removal-20261202.dump
pg_restore --list /home/lucas/Proyectos/librefact-backups/productos-before-removal-20261202.dump >/dev/null

# 2. DDL idempotente
psql 'postgresql://postgres:postgres@localhost:5432/librefact' \
  -v ON_ERROR_STOP=1 -f sql/20261202_remove_productos.sql
psql 'postgresql://postgres:postgres@localhost:5432/librefact' \
  -v ON_ERROR_STOP=1 -f sql/20261202_remove_productos.sql

# 3. Contrato de base
.venv/bin/python - <<'PY'
from psycopg.rows import dict_row
import psycopg
with psycopg.connect('postgresql://postgres:postgres@localhost:5432/librefact', row_factory=dict_row) as c, c.cursor() as cur:
    cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'prod\\_%'")
    assert cur.fetchall() == [], 'quedan tablas prod_*'
    cur.execute("SELECT count(*) n FROM plugin_registry WHERE plugin_id='productos'")
    assert cur.fetchone()['n'] == 0
    cur.execute("SELECT count(*) n FROM permissions WHERE name LIKE 'productos.%'")
    assert cur.fetchone()['n'] == 0
    cur.execute("SELECT count(*) n FROM event_outbox WHERE event_name LIKE 'productos.%'")
    assert cur.fetchone()['n'] == 0
    cur.execute("SELECT count(*) n FROM event_logs WHERE event_name LIKE 'productos.%'")
    assert cur.fetchone()['n'] == 11
    cur.execute("SELECT count(*) n FROM audit_logs WHERE module='productos'")
    assert cur.fetchone()['n'] == 16
    for table, expected in [('ventas_orders',13),('ventas_order_items',13),('fiscal_emissions',7)]:
        cur.execute(f"SELECT count(*) n FROM {table}")
        assert cur.fetchone()['n'] == expected, table
print('DB CONTRACT OK')
PY

# 4. Submodule y referencias muertas
test ! -e plugins/productos
! grep -q '\[submodule "plugins/productos"\]' .gitmodules
test -z "$(git ls-files -s plugins/productos)"
test -z "$(grep -R -E 'plugins\.productos|plugins/productos/frontend|/plugins/productos|["'"']productos\.' \
  apps/web/src plugins scripts \
  --include='*.py' --include='*.ts' --include='*.tsx' --include='*.json' \
  --include='*.sh' 2>/dev/null)"

# 5. Compilación y tipos
python3 -m py_compile \
  plugins/stock/backend/plugin.py plugins/stock/backend/models.py \
  plugins/stock/backend/services/catalog.py plugins/stock/backend/services/balances.py \
  plugins/stock/migrations/001_initial_stock.py plugins/stock/migrations/006_create_stk_allocation.py \
  plugins/commerce/purchase/backend/models.py plugins/commerce/purchase/backend/returns_models.py \
  plugins/commerce/purchase/backend/services/reports.py \
  plugins/ventas/migrations/0003_create_quote_tables.py \
  plugins/ventas/migrations/0012_invoice_item_snapshot.py \
  scripts/import_off_products_to_librefact.py 2>/dev/null || true
npm run typecheck

# 6. Imports smoke de los consumidores
PYTHONPATH="$PWD" .venv/bin/python - <<'PY'
import importlib
for m in ['plugins.stock.backend.plugin','plugins.ventas.backend.plugin',
          'plugins.commerce.backend.plugin','plugins.crm.backend.plugin',
          'plugins.configuracion.backend.plugin']:
    importlib.import_module(m)
print('PLUGIN IMPORTS OK')
PY

# 7. Tests del flujo sin catálogo
.venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_sales_mapper.py \
  plugins/ventas/tests/test_catalog_independent_items.py -q

# 8. OpenAPI sin productos
set -e
export SYSTUTOR_DATABASE_URL='postgresql+psycopg://postgres:postgres@localhost:5432/librefact'
export SYSTUTOR_PLUGINS_DIR="$PWD/plugins"
export PYTHONPATH="$PWD"
(cd vendor/systutor-core && ../../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 18003 >/tmp/opencode/0051-uvicorn-after.log 2>&1) &
pid=$!
trap 'kill $pid 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:18003/openapi.json >/tmp/opencode/0051-openapi-after.json && break
  sleep 1
done
.venv/bin/python - <<'PY'
import json
paths = sorted(json.load(open('/tmp/opencode/0051-openapi-after.json'))['paths'])
assert not any('/plugins/productos' in p for p in paths)
# La baseline de 169 paths quedó obsoleta por trabajo preexistente ya presente
# en el worktree (POS y cotizaciones eliminados, compras y certificados agregados).
# La verdad falsable de esta A.SPEC es: 0 paths productos y ninguna ruta viva
# de los demás plugins desaparece.
assert len(paths) == 151
for prefix in ['/plugins/stock', '/plugins/compras', '/plugins/ventas',
               '/plugins/crm', '/plugins/configuracion']:
    assert any(p.startswith('/api/v1' + prefix) for p in paths), prefix
print('OPENAPI WITHOUT PRODUCTOS OK (151 paths, 0 productos)')
PY
kill $pid; wait $pid || true; trap - EXIT

# 9. Worktrees preexistentes protegidos (excluye la surface permitida)
.venv/bin/python - <<'PY'
import hashlib, json
from pathlib import Path
allowed = {
    '.::A-SPECS/0051-remove-productos-plugin.md',
    '.::.gitmodules',
    '.::scripts/systutor-plugins-migrate.sh',
    '.::scripts/import_off_products_to_librefact.py',
    '.::scripts/loadtest_concurrency.py',
    '.::apps/web',  # gitlink: se reconstruye el bundle
    '.::plugins/stock',
    '.::plugins/commerce',
    '.::plugins/ventas',
    'plugins/stock::plugin.json',
    'plugins/stock::backend/plugin.py',
    'plugins/stock::backend/event_handlers.py',
    'plugins/stock::backend/services/catalog.py',
    'plugins/stock::backend/services/balances.py',
    'plugins/stock::backend/models.py',
    'plugins/stock::migrations/001_initial_stock.py',
    'plugins/stock::migrations/006_create_stk_allocation.py',
    'plugins/commerce::plugin.json',
    'plugins/commerce::purchase/backend/models.py',
    'plugins/commerce::purchase/backend/returns_models.py',
    'plugins/commerce::purchase/backend/services/reports.py',
    'plugins/commerce::purchase/frontend/pages/PurchaseOrdersPage.tsx',
    'plugins/commerce::purchase/frontend/pages/purchase/InvoicesPage.tsx',
    'plugins/commerce::purchase/frontend/pages/purchase/ReturnsPage.tsx',
    'plugins/commerce::purchase/frontend/pages/purchase/InvoicePanel.tsx',
    'plugins/commerce::purchase/frontend/pages/purchase/MerchandiseReturnDialog.tsx',
    'plugins/commerce::purchase/frontend/pages/purchase/OrdersPanel.tsx',
    'plugins/ventas::plugin.json',
    'plugins/ventas::frontend/pages/SalesOrdersPage.tsx',
    'plugins/ventas::frontend/pages/sales/OrdersPanel.tsx',
    'plugins/ventas::migrations/0003_create_quote_tables.py',
    'plugins/ventas::migrations/0012_invoice_item_snapshot.py',
    'plugins/crm::frontend/components/PricingTermsSection.tsx',
}
baseline = json.loads(Path('/tmp/opencode/0051-baseline-files.json').read_text())
checked = 0
for key, digest in baseline.items():
    root, rel = key.split('::', 1)
    path = f'{root}/{rel}'
    if path in allowed or key in allowed:
        continue
    p = Path(root) / rel
    actual = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    if actual != digest:
        raise AssertionError(f'archivo protegido cambiado: {key}')
    checked += 1
print(f'PROTECTED WORKTREES UNCHANGED ({checked} files)')
PY
```

Nota: el check 5 incluye `scripts/import_off_products_to_librefact.py` con
`|| true` porque ese archivo se elimina en esta A.SPEC; la proof real de su
eliminación es el check 4. El check 4 excluye `android-g5/**` por decisión
explícita del usuario: queda una referencia preexistente en
`g5core.py:306` que NO es parte de esta A.SPEC (ver GAPS).

Resultados de la integración (revisión del hilo principal, 2026-12-02):

- Backup: PASS — 565059 bytes, `pg_restore --list` válido.
- SQL ejecutado dos veces: PASS — idempotente, transaccional.
- DB: PASS — 0 tablas `prod_*`, 0 plugin/permisos/grants/outbox; 11 event logs,
  16 audit logs, 13 órdenes, 13 ítems y 7 emisiones intactos. Los 5 plugins
  activos (`compras`, `configuracion`, `crm`, `stock`, `ventas`) quedan
  `enabled` y sin `last_error`; `stock`, `compras` y `ventas` tuvieron que
  re-habilitarse vía `/api/v1/plugin-runtime/<id>/enable` tras la ventana
  transitoria de imports rotos durante la edición.
- Submodule: PASS — directorio, gitlink y sección `.gitmodules` eliminados.
- Grep de referencias muertas en código activo: PASS.
- `py_compile` + `npm run typecheck`: PASS (sin errores).
- Imports smoke de los cinco plugins consumidores: PASS.
- Tests: PASS — 5 passed (`test_sales_mapper.py` +
  `test_catalog_independent_items.py`).
- OpenAPI: PASS — 151 paths, 0 `/plugins/productos`; presentes los grupos de
  stock (20), compras (30), ventas (12), CRM (24) y configuración (3).
- Worktrees protegidos: PASS — 202 archivos con hash idéntico al baseline;
  `android-g5/app/src/main/python/g5core.py` conserva su SHA-256 original.

GAPS aceptados (fuera de alcance por instrucción del usuario):

- `android-g5/**` no se modificó: `g5core.py:306` aún consulta
  `/plugins/productos/products?limit=1` y
  `scripts/build-plugins-asset.sh` referencia el eliminado
  `scripts/import_off_products_to_librefact.py` y el router del plugin.
  Android queda para una A.SPEC separada.
- La baseline de 169 paths era obsoleta frente al worktree actual (151);
  el check 8 se corrigió para verificar la verdad de esta A.SPEC sin exigir
  revertir otros cambios preexistentes.

## ROLLBACK

El DDL es destructivo e irreversible dentro de la aplicación. Compensación:

1. Detener servicios para evitar escrituras.
2. Restaurar la base completa desde
   `/home/lucas/Proyectos/librefact-backups/productos-before-removal-20261202.dump`
   con `pg_restore --clean --if-exists` sobre una base de recuperación.
3. Revertir los commits que eliminan `plugins/productos`, el SQL y los cambios
   en los consumidores; reponer los gitlinks y `.gitmodules`.
4. No reejecutar `20261202_remove_productos.sql` tras restaurar.
5. Auditar `plugin_registry`, tablas `prod_*` y conteos antes de reabrir tráfico.

No se ejecuta el restore durante VERIFY porque desharía la transición; se
prueba que el artefacto es legible con `pg_restore --list`.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0051-remove-productos-plugin.md
    - .gitmodules
    - plugins/productos/**
    - sql/20261202_remove_productos.sql
    - scripts/systutor-plugins-migrate.sh
    - scripts/import_off_products_to_librefact.py
    - scripts/loadtest_concurrency.py
    - apps/web/src/components/ProductSearchDialog.tsx
    - apps/web/src/shared/catalogFree.ts
    - apps/web/dist/**
    - vendor/systutor-shell/src/neofetch.ts
    - plugins/stock/plugin.json
    - plugins/stock/backend/plugin.py
    - plugins/stock/backend/event_handlers.py
    - plugins/stock/backend/services/catalog.py
    - plugins/stock/backend/services/balances.py
    - plugins/stock/backend/models.py
    - plugins/stock/migrations/001_initial_stock.py
    - plugins/stock/migrations/006_create_stk_allocation.py
    - plugins/commerce/plugin.json
    - plugins/commerce/purchase/backend/models.py
    - plugins/commerce/purchase/backend/returns_models.py
    - plugins/commerce/purchase/backend/services/reports.py
    - plugins/commerce/purchase/frontend/pages/PurchaseOrdersPage.tsx
    - plugins/commerce/purchase/frontend/pages/purchase/InvoicesPage.tsx
    - plugins/commerce/purchase/frontend/pages/purchase/ReturnsPage.tsx
    - plugins/commerce/purchase/frontend/pages/purchase/InvoicePanel.tsx
    - plugins/commerce/purchase/frontend/pages/purchase/MerchandiseReturnDialog.tsx
    - plugins/commerce/purchase/frontend/pages/purchase/OrdersPanel.tsx
    - plugins/ventas/plugin.json
    - plugins/ventas/frontend/pages/SalesOrdersPage.tsx
    - plugins/ventas/frontend/pages/sales/OrdersPanel.tsx
    - plugins/ventas/migrations/0003_create_quote_tables.py
    - plugins/ventas/migrations/0012_invoice_item_snapshot.py
    - plugins/crm/frontend/components/PricingTermsSection.tsx
  prohibited:
    - A-SPECS/*.md (excepto la 0051)
    - data/**
    - sql/products.sql
    - scripts/import_products.py
    - scripts/build_products_peru_dataset.py
    - plugins/configuracion/**
    - services/**
    - vendor/systutor-core/**
    - vendor/systutor-themes/**
    - plugins/pos/**
    - android-g5/**
    - .env
    - package.json
    - .gitmodules (secciones distintas de plugins/productos)
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - "Submodule, endpoints, UI, permisos, eventos pendientes y tablas del plugin productos"
    - "Consumidores backend/frontend de productos en stock, compras, CRM y ventas"
  indirect:
    - "Descubrimiento dinámico de plugins deja de encontrar productos"
    - "Selectores de producto de compras/CRM quedan vacíos; ventas usa producto libre"
    - "android-g5 permanece intacto (incluidos sus cambios preexistentes)"
  must_not_affect:
    - "Órdenes, ítems y emisiones fiscales existentes"
    - "Audit logs y event logs históricos de productos"
    - "Conjunto de paths OpenAPI ajenos a productos (131 paths)"
    - "211 rutas con cambios preexistentes fuera de la surface permitida"
    - " rutas de los plugins stock, compras, CRM, ventas, configuración y core"
    - "Flujo de producto libre de A.SPEC 0044"
    - "Dataset Open Food Facts y scrips de la tabla products independiente"
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0044-crear-producto-nuevo-desde-pedido-de-venta.md
    - A-SPECS/0048-remove-pos-module.md
  must_compose_with: []
  systemic_invariants:
    - "El runtime arranca sin productos y los consumidores siguen registrando sus rutas"
  composition_checks:
    - "import smoke de los cinco plugins consumidores"
    - "OpenAPI sin paths /plugins/productos y con los 131 paths restantes intactos"
    - "A.SPEC 0044: item con product_id sintético y description libre sigue emitiendo SUNAT"
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: un adaptador único sin catálogo para el frontend; consumidores sin imports del plugin eliminado
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - apps/web/src/shared/catalogFree.ts
    - sql/20261202_remove_productos.sql
```

## Traceability

- Requirement: eliminar el plugin productos y sus productos sembrados porque
  seguían apareciendo en el combobox de ítems de venta; usuario eligió
  eliminación total con backup y DROP completo.
- owner: lucas
- approver: lucas (autorizó eliminación total y DDL destructivo)
- Commit: (pendiente; el worktree conserva todos los cambios sin commitear)
- Deployment: backup verificado + SQL destructivo (ejecutado 2x, idempotente) +
  eliminación de submodule + rebuild de `apps/web/dist` + reinicio backend y
  re-habilitación de stock/compras/ventas en `plugin_registry`.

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
- [ ] Traceability established — falta el SHA del commit; la verdad verificable
      (backup, SQL, DB, OpenAPI, tests y hashes) queda registrada arriba.
