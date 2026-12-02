# A.SPEC 0049 — Eliminar cotizaciones de ventas

> `risk: normal` — El cambio elimina superficies y tablas sin datos ni vínculos activos.

## WHY

Cotizaciones es una función ERP ajena al producto de facturación electrónica y aún aparece en UI, API, permisos, eventos y esquema.

## WHAT

El plugin Ventas deja de exponer o registrar cotizaciones y la migración 0013 elimina sus tablas, la relación opcional desde órdenes y sus permisos/grants y outbox pendientes.

## SCOPE

- Eliminar frontend, backend y tests exclusivos de cotizaciones.
- Eliminar ruta, navegación, permisos y eventos registrados de cotizaciones.
- Eliminar `source_quote_id` del modelo y de la base.
- Añadir y aplicar la migración 0013 de limpieza.
- Hacer autocontenida la migración histórica 0003 para que no importe código eliminado.
- Mantener intacto el historial fiscal y comercial no relacionado.

## OUT OF SCOPE

- Reescribir migraciones históricas 0001–0012.
- Cambiar pedidos, emisiones SUNAT, catálogo o CRM.
- Eliminar logs históricos ya emitidos.

## CONTRACT

- No existe ruta web ni API activa de cotizaciones.
- No existen tablas `ventas_quote_drafts`, `ventas_quote_items` ni columna `ventas_orders.source_quote_id`.
- No se registran permisos ni eventos `ventas.quote.*`.
- No quedan permisos/grants ni eventos pendientes de cotizaciones en runtime.

## INVARIANTS

```yaml
invariants:
  - Las filas de órdenes de venta existentes no se eliminan ni actualizan por la migración 0013.
  - Las filas de emisiones fiscales existentes no se eliminan ni actualizan por la migración 0013.
  - Los event_logs históricos no se eliminan.
  - Los flujos activos de pedidos y emisiones siguen compilando y probando correctamente.
```

## VERIFICATION

1. `python3 -m py_compile plugins/ventas/backend/models.py plugins/ventas/backend/plugin.py plugins/ventas/backend/routers/__init__.py plugins/ventas/migrations/0013_remove_quotes.py`
2. `npm run plugins:migrate`
3. `npm run typecheck`
4. `PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/ventas/tests plugins/ventas/facturacion/tests -q`
5. `services/greenter-adapter/vendor/bin/phpunit --colors=never services/greenter-adapter/tests`
6. SQL evidence: PASS — quote tables and `source_quote_id` absent; `ventas.quote.%` permissions/grants and pending outbox count zero; orders `13 → 13`, emissions `7 → 7`, and no historical event logs were deleted (`277 → 278`, one migration audit event added).
7. Router OpenAPI evidence: PASS — no path contains `/cotizaciones`; order and emission paths remain present. The aggregate runtime has Ventas installed but disabled, so router-level OpenAPI is the applicable registration proof.
8. Repository search evidence: PASS — no active references matching `cotizacion|cotizaciones|QuoteDraft|QuoteItem|source_quote_id|ventas_quote|ventas.quote` outside historical/removal migrations and this A.SPEC.

## ROLLBACK

Irreversible removal after verified zero quote rows and zero linked orders. Recovery requires restoring the database/code backup; historical migrations remain as schema provenance. Runtime audit logs are preserved and pending quote deliveries are deleted to prevent replay.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0049-remove-sales-quotes.md
    - plugins/ventas/frontend/register.ts
    - plugins/ventas/frontend/pages/CotizacionesPage.tsx
    - plugins/ventas/backend/routers/__init__.py
    - plugins/ventas/backend/models.py
    - plugins/ventas/backend/plugin.py
    - plugins/ventas/plugin.json
    - plugins/ventas/cotizacion/**
    - plugins/ventas/tests/frontend/cotizacion-crear.test.tsx
    - plugins/ventas/migrations/0003_create_quote_tables.py
    - plugins/ventas/migrations/0013_remove_quotes.py
    - plugins/ventas/README.md
  prohibited:
    - plugins/ventas/migrations/0001_create_sales_order_tables.py
    - plugins/ventas/migrations/0002_order_source_quote.py
    - plugins/ventas/migrations/0004_add_order_foreign_keys.py
    - plugins/ventas/facturacion/**
    - services/greenter-adapter/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [ventas frontend, ventas API, ventas database schema, ventas permissions and events]
  indirect: [plugin runtime registration]
  must_not_affect: [sales orders, fiscal emissions, historical event logs]
```

## Composition

```yaml
composition:
  requires_aspecs: [0048]
  must_compose_with: [0014, 0027, 0046]
  systemic_invariants:
    - La limpieza de cotizaciones no restaura POS ni acopla despacho con stock.
    - Los tipos de comprobante y la emisión fiscal continúan operativos.
  composition_checks:
    - La búsqueda activa no contiene imports o rutas de POS ni llamadas de stock desde despacho.
    - Los tests de ventas/facturación y Greenter pasan después de aplicar 0013.
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: [plugins/ventas/migrations/0013_remove_quotes.py]
```

## Traceability

- Requirement: Eliminar Cotizaciones completamente.
- owner: OpenCode
- approver: Lucas
- Commit: pending
- Deployment: local database migration

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed
- [ ] Rollback / compensation is honest
- [ ] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
