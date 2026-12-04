from __future__ import annotations

from sqlalchemy import text

revision = "0009"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS customer_address TEXT"))
    bind.execute(
        text("ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS tax_rate NUMERIC(5, 2) NOT NULL DEFAULT 18")
    )


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_order_items DROP COLUMN IF EXISTS tax_rate"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS customer_address"))
