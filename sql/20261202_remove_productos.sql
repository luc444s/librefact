-- A.SPEC 0051 — Remove the productos plugin and its persistent catalog state.
--
-- Destructive but idempotent and transactional. A verified custom-format
-- backup lives at
--   /home/lucas/Proyectos/librefact-backups/productos-before-removal-20261202.dump
-- Historical event_logs (11) and audit_logs (16) are intentionally preserved;
-- only the pending outbox rows are removed. product_id columns of stock and
-- purchase tables are kept as opaque identifiers after their FKs are dropped.

BEGIN;

-- 1. Incoming foreign keys owned by live plugins. Drop them before the
--    referenced prod_* tables so no CASCADE can remove live rows.
ALTER TABLE public.com_merchandise_return_lines
    DROP CONSTRAINT IF EXISTS com_merchandise_return_lines_product_id_fkey;
ALTER TABLE public.com_purchase_items
    DROP CONSTRAINT IF EXISTS com_purchase_items_product_id_fkey;
ALTER TABLE public.com_supplier_invoice_lines
    DROP CONSTRAINT IF EXISTS com_supplier_invoice_lines_product_id_fkey;
ALTER TABLE public.stk_allocation
    DROP CONSTRAINT IF EXISTS stk_allocation_product_id_fkey;
ALTER TABLE public.stk_balance
    DROP CONSTRAINT IF EXISTS stk_balance_product_id_fkey;
ALTER TABLE public.stk_config
    DROP CONSTRAINT IF EXISTS stk_config_product_id_fkey;
ALTER TABLE public.stk_ledger
    DROP CONSTRAINT IF EXISTS stk_ledger_product_id_fkey;

-- 2. Pending events only; the immutable history stays in event_logs.
DELETE FROM public.event_outbox WHERE event_name LIKE 'productos.%';

-- 3. Grants and permissions.
DELETE FROM public.role_permissions AS rp
 USING public.permissions AS p
 WHERE rp.permission_id = p.id
   AND p.name LIKE 'productos.%';
DELETE FROM public.permissions WHERE name LIKE 'productos.%';

-- 4. Plugin registration.
DELETE FROM public.plugin_registry WHERE plugin_id = 'productos';

-- 5. Catalog tables, children before parents.
DROP TABLE IF EXISTS public.prod_barcodes;
DROP TABLE IF EXISTS public.prod_costs;
DROP TABLE IF EXISTS public.prod_media;
DROP TABLE IF EXISTS public.prod_prices;
DROP TABLE IF EXISTS public.prod_promotions;
DROP TABLE IF EXISTS public.prod_tax_config;
DROP TABLE IF EXISTS public.prod_products;
DROP TABLE IF EXISTS public.prod_groups;
DROP TABLE IF EXISTS public.prod_subline;
DROP TABLE IF EXISTS public.prod_lines;
DROP TABLE IF EXISTS public.prod_brands;
DROP TABLE IF EXISTS public.prod_categories;
DROP TABLE IF EXISTS public.prod_conditions;
DROP TABLE IF EXISTS public.prod_insumo_types;
DROP TABLE IF EXISTS public.prod_status;
DROP TABLE IF EXISTS public.prod_subcategories;
DROP TABLE IF EXISTS public.prod_units;

COMMIT;
