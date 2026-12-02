# A.SPEC 0048 — Remove the POS module

> `risk: high` — elimina un módulo completo y ejecuta DDL destructivo sobre
> tablas con datos. El approver confirmó que ya existe respaldo; la ejecución
> genera además un respaldo verificable previo al DROP.

## WHY

POS implementa sesiones de caja, pagos, productos rápidos y checkout con stock.
Es gestión comercial/inventario y contradice la responsabilidad exclusiva de
facturación electrónica. Ocultarlo dejaría backend, permisos, eventos, tablas y
dependencias activas; debe desaparecer por completo.

## WHAT

Eliminar todo `plugins/pos`, retirar su estado persistente del runtime y borrar
sus tablas, permisos, grants y eventos pendientes mediante una migración SQL
transaccional. Preservar órdenes de venta, comprobantes fiscales, auditorías y
event logs históricos. Generar y validar un backup PostgreSQL completo antes de
ejecutar el DDL.

Verdad falsable: **el repositorio, runtime, OpenAPI y base activa no contienen
el módulo POS, mientras los comprobantes y su trazabilidad histórica siguen
intactos.**

## SCOPE

- Borrar los 34 archivos versionados bajo `plugins/pos/`.
- Agregar `sql/20261201_remove_pos.sql` idempotente y transaccional.
- Antes del DDL, crear backup custom-format en
  `/home/lucas/Proyectos/librefact-backups/pos-before-removal-20261201.dump`.
- Eliminar de base:
  - `pos_payments` (3 filas baseline).
  - `pos_cash_sessions` (2 filas baseline).
  - 9 filas pendientes `event_outbox` con `event_name LIKE 'pos.%'`.
  - 5 grants de roles para permisos `pos.%`.
  - 5 permisos `pos.%`.
  - registro `plugin_registry.plugin_id = 'pos'`.
- Conservar 9 `event_logs` POS y 9 `audit_logs` POS como historial inmutable.

## OUT OF SCOPE

- Borrar o modificar `ventas_orders`, `ventas_order_items`, `fiscal_emissions`
  o sus datos, aunque pagos POS los hayan referenciado.
- Borrar `event_logs` o `audit_logs` históricos de POS.
- Modificar stock, ventas, productos, configuración, compras, core o web shell.
- Eliminar documentos históricos `A-SPECS/0023`, `0024`, `0026`, `0031` ni
  referencias históricas en docs/A-SPECS.
- Eliminar aún el tema visual `bodega_express`; no es una dependencia runtime
  del plugin POS.

## CONTRACT

Precondiciones observadas en la base:

- `pos_cash_sessions`: 2 filas.
- `pos_payments`: 3 filas.
- `plugin_registry`: un registro POS habilitado/migración 0001.
- 5 permisos y 5 grants `pos.%`.
- 9 eventos POS pendientes; 9 event logs y 9 audit logs históricos.
- El approver `lucas` confirma respaldo existente.

Postcondiciones:

- `plugins/pos` no existe y ningún código activo importa `plugins.pos`, llama
  `/plugins/pos` ni declara permisos/eventos `pos.*`.
- No existen tablas `pos_cash_sessions` ni `pos_payments`.
- No existen registro de plugin, permisos, grants ni outbox pendiente POS.
- Permanecen exactamente 9 `event_logs` y 9 `audit_logs` POS.
- Permanecen 13 órdenes, 13 ítems de venta y 7 emisiones fiscales baseline.
- El runtime inicia y OpenAPI no contiene paths `/plugins/pos`.
- El backup custom-format existe, no está vacío y `pg_restore --list` lo valida.

## INVARIANTS

```yaml
invariants:
  - Las 13 ventas_orders, 13 ventas_order_items y 7 fiscal_emissions permanecen.
  - Los 9 event_logs y 9 audit_logs históricos de POS permanecen.
  - El conjunto exacto de paths OpenAPI ajenos a POS permanece igual a la baseline de 161 paths.
  - Los archivos modificados/no rastreados preexistentes de ventas, stock, web y compras (plugins/commerce) conservan paths, estados y hashes SHA-256 baseline.
  - La migración corre dentro de una transacción y usa DROP TABLE IF EXISTS en orden hijo-antes-padre.
  - El backup es legible por pg_restore antes de ejecutar el DDL.
  - El runtime carga sin POS y sin referencias huérfanas a su backend o frontend.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
mkdir -p /home/lucas/Proyectos/librefact-backups
pg_dump --format=custom --file=/home/lucas/Proyectos/librefact-backups/pos-before-removal-20261201.dump \
  'postgresql://postgres:postgres@localhost:5432/librefact'
test -s /home/lucas/Proyectos/librefact-backups/pos-before-removal-20261201.dump
pg_restore --list /home/lucas/Proyectos/librefact-backups/pos-before-removal-20261201.dump >/dev/null

psql 'postgresql://postgres:postgres@localhost:5432/librefact' \
  -v ON_ERROR_STOP=1 -f sql/20261201_remove_pos.sql

test ! -e plugins/pos
test -z "$(grep -R -E 'plugins\.pos|/plugins/pos|["'"']pos\.' \
  apps android-g5 plugins scripts services vendor/systutor-core/src \
  --include='*.py' --include='*.ts' --include='*.tsx' --include='*.json' --include='*.sh' 2>/dev/null)"

.venv/bin/python - <<'PY'
from sqlalchemy import create_engine, text
db = create_engine('postgresql+psycopg://postgres:postgres@localhost:5432/librefact')
with db.connect() as conn:
    assert conn.scalar(text("SELECT to_regclass('public.pos_payments')")) is None
    assert conn.scalar(text("SELECT to_regclass('public.pos_cash_sessions')")) is None
    assert conn.scalar(text("SELECT count(*) FROM plugin_registry WHERE plugin_id='pos'")) == 0
    assert conn.scalar(text("SELECT count(*) FROM permissions WHERE name LIKE 'pos.%'")) == 0
    permission_ids = (
        'f2d9a75d-58ff-4272-b7fa-cc14950e55fc',
        '902b5f87-c26d-4145-852b-b999a84e51d8',
        '6c6bd6f3-b442-461c-aa81-6e1fd23946f5',
        'ae2fb9c4-cc2d-4a7e-b3c4-f1de27db8aa8',
        '23f2b517-9c39-4c55-a298-652e517071e4',
    )
    assert conn.scalar(text('SELECT count(*) FROM role_permissions WHERE permission_id = ANY(:ids)'), {'ids': list(permission_ids)}) == 0
    assert conn.scalar(text("SELECT count(*) FROM event_outbox WHERE event_name LIKE 'pos.%'")) == 0
    assert conn.scalar(text("SELECT count(*) FROM event_logs WHERE event_name LIKE 'pos.%'")) == 9
    assert conn.scalar(text("SELECT count(*) FROM audit_logs WHERE module='pos'")) == 9
    assert conn.scalar(text('SELECT count(*) FROM ventas_orders')) == 13
    assert conn.scalar(text('SELECT count(*) FROM ventas_order_items')) == 13
    assert conn.scalar(text('SELECT count(*) FROM fiscal_emissions')) == 7
print('POS REMOVAL DB CONTRACT OK')
PY

# El estado preexistente fue capturado antes de GENERATOR. Fuera de la surface
# permitida no puede aparecer ningún cambio nuevo.
git status --porcelain | \
  grep -vE '^.. (plugins/pos(/|$)|sql/20261201_remove_pos\.sql$)' \
  >/tmp/opencode/0048-status-after.txt
diff -u /tmp/opencode/0048-status-before.txt /tmp/opencode/0048-status-after.txt

.venv/bin/python - <<'PY'
import hashlib
import json
import subprocess
from pathlib import Path
for name, root in [('ventas', 'plugins/ventas'), ('stock', 'plugins/stock'), ('web', 'apps/web'), ('commerce', 'plugins/commerce')]:
    lines = subprocess.run(['git', '-C', root, 'status', '--porcelain'], capture_output=True, text=True, check=True).stdout.splitlines()
    state = []
    for line in lines:
        relative = line[3:].split(' -> ')[-1]
        path = Path(root) / relative
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        state.append((line[:2], relative, digest))
    baseline = json.loads(Path(f'/tmp/opencode/0048-{name}-tree-before.json').read_text())
    assert state == [tuple(item) for item in baseline], (name, baseline, state)
print('PROTECTED WORKTREES UNCHANGED')
PY

# Compras/commerce, además de estar cubierto por el baseline global, permanece
# sin cambios internos.
test -z "$(git -C plugins/commerce status --porcelain)"

npm run typecheck

set -e
export SYSTUTOR_DATABASE_URL='postgresql+psycopg://postgres:postgres@localhost:5432/librefact'
export SYSTUTOR_PLUGINS_DIR="$PWD/plugins"
export PYTHONPATH="$PWD"
(cd vendor/systutor-core && ../../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 18001 >/tmp/opencode/remove-pos-uvicorn.log 2>&1) &
server_pid=$!
trap 'kill $server_pid 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:18001/openapi.json >/tmp/opencode/remove-pos-openapi.json && break
  sleep 1
done
.venv/bin/python - <<'PY'
import json
paths = json.load(open('/tmp/opencode/remove-pos-openapi.json'))['paths']
assert not any('/plugins/pos' in path for path in paths)
before = json.load(open('/tmp/opencode/0048-openapi-before.json'))
after = sorted(paths)
assert after == before, (set(before) - set(after), set(after) - set(before))
assert len(after) == 161
print('OPENAPI WITHOUT POS OK')
PY
kill $server_pid
wait $server_pid || true
trap - EXIT
```

## ROLLBACK

El DDL es destructivo e irreversible dentro de la aplicación. Compensación:

1. Detener servicios para evitar escrituras.
2. Restaurar la base completa desde
   `/home/lucas/Proyectos/librefact-backups/pos-before-removal-20261201.dump`
   con `pg_restore --clean --if-exists` sobre una base vacía o de recuperación.
3. Revertir el commit que elimina `plugins/pos` y el SQL.
4. No reejecutar `20261201_remove_pos.sql` tras restaurar.
5. Auditar `plugin_registry`, tablas POS y conteos antes de reabrir tráfico.

No se ejecuta el restore durante VERIFY porque desharía intencionalmente la
transición; se prueba que el artefacto es legible con `pg_restore --list`.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/pos/**
    - sql/20261201_remove_pos.sql
  prohibited:
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/productos/**
    - plugins/configuracion/**
    - plugins/commerce/**
    - apps/**
    - android-g5/**
    - services/**
    - vendor/**
    - scripts/**
    - .gitmodules
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - "Plugin, endpoints, UI, permisos, eventos pendientes y tablas POS"
  indirect:
    - "Descubrimiento dinámico backend/frontend deja de encontrar POS"
    - "Pagos POS históricos desaparecen de la base activa, conservados en backup"
  must_not_affect:
    - "Órdenes, ítems y emisiones fiscales existentes"
    - "Audit logs y event logs históricos de POS"
    - "Conjunto de 161 paths OpenAPI ajenos a POS"
    - "Paths, estados y hashes SHA-256 preexistentes de ventas, stock, web y compras (plugins/commerce)"
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks:
    - "Runtime inicia sin POS y OpenAPI no expone /plugins/pos."
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - sql/20261201_remove_pos.sql
```

## Traceability

- Requirement: eliminar POS porque caja, checkout y productos rápidos son
  gestión comercial/inventario, no facturación electrónica.
- owner: lucas
- approver: lucas (confirmó respaldo existente y autorizó eliminación)
- Commit: (pendiente)
- Deployment: backup verificado + SQL destructivo + eliminación de código +
  reinicio backend/rebuild frontend.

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
