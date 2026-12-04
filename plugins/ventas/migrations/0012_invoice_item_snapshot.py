from __future__ import annotations

from sqlalchemy import inspect, text

revision = "0012"


def upgrade(db) -> None:
    bind = db.connection()
    statements = (
        "ALTER TABLE ventas_order_items ALTER COLUMN product_id DROP NOT NULL",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS product_code VARCHAR(50)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS sunat_product_code VARCHAR(20)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS sunat_product_scheme VARCHAR(20)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS unit_code VARCHAR(10)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS unit_scheme VARCHAR(20)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS unit_value NUMERIC(14,4)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS discount_amount NUMERIC(14,2)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS tax_affectation_code VARCHAR(4)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS subtotal NUMERIC(14,2)",
        "ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS tax_amount NUMERIC(14,2)",
    )
    for statement in statements:
        bind.execute(text(statement))

    # Historical snapshot enrichment from the catalog is best-effort: the
    # productos plugin (and its prod_* tables) is gone after A.SPEC 0051.
    # Items captured without a catalog are populated by the fallback below.
    if "prod_products" in inspect(bind).get_table_names():
        bind.execute(text("""
            UPDATE ventas_order_items AS item
            SET description = COALESCE(NULLIF(item.description, ''), product.name, 'Producto'),
                product_code = COALESCE(item.product_code, product.sku),
                sunat_product_code = COALESCE(item.sunat_product_code, product.tax_product_code),
                sunat_product_scheme = COALESCE(item.sunat_product_scheme, product.tax_product_scheme),
                unit_code = COALESCE(item.unit_code, unit.tax_unit_code, 'NIU'),
                unit_scheme = COALESCE(item.unit_scheme, unit.tax_unit_scheme),
                unit_value = COALESCE(item.unit_value, ROUND(item.unit_price / (1 + item.tax_rate / 100), 4)),
                discount_amount = COALESCE(item.discount_amount, 0),
                tax_affectation_code = COALESCE(item.tax_affectation_code, '10'),
                subtotal = COALESCE(item.subtotal, ROUND((item.unit_price / (1 + item.tax_rate / 100)) * item.quantity, 2)),
                tax_amount = COALESCE(item.tax_amount, item.line_total - ROUND((item.unit_price / (1 + item.tax_rate / 100)) * item.quantity, 2))
            FROM prod_products AS product
            LEFT JOIN prod_units AS unit ON unit.id = product.unit_id
            WHERE product.id = item.product_id
        """))
    bind.execute(text("""
        UPDATE ventas_order_items
        SET description = COALESCE(NULLIF(description, ''), 'Producto'),
            unit_code = COALESCE(unit_code, 'NIU'),
            unit_value = COALESCE(unit_value, ROUND(unit_price / (1 + tax_rate / 100), 4)),
            discount_amount = COALESCE(discount_amount, 0),
            tax_affectation_code = COALESCE(tax_affectation_code, '10'),
            subtotal = COALESCE(subtotal, ROUND((unit_price / (1 + tax_rate / 100)) * quantity, 2)),
            tax_amount = COALESCE(tax_amount, line_total - ROUND((unit_price / (1 + tax_rate / 100)) * quantity, 2))
    """))
    for column in ("description", "unit_code", "unit_value", "discount_amount", "tax_affectation_code", "subtotal", "tax_amount"):
        bind.execute(text(f"ALTER TABLE ventas_order_items ALTER COLUMN {column} SET NOT NULL"))
    bind.execute(text("ALTER TABLE ventas_order_items ALTER COLUMN unit_code SET DEFAULT 'NIU'"))
    bind.execute(text("ALTER TABLE ventas_order_items ALTER COLUMN discount_amount SET DEFAULT 0"))
    bind.execute(text("ALTER TABLE ventas_order_items ALTER COLUMN tax_affectation_code SET DEFAULT '10'"))


def downgrade(db) -> None:
    raise RuntimeError("0012 is an immutable fiscal snapshot migration and cannot be downgraded safely")
