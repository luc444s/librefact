from __future__ import annotations

from sqlalchemy import text

revision = "0006"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS document_type VARCHAR(20) NOT NULL DEFAULT 'FACTURA'"))
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS customer_document_type VARCHAR(20)"))
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS customer_document_number VARCHAR(32)"))
    bind.execute(text("ALTER TABLE ventas_orders ALTER COLUMN customer_id DROP NOT NULL"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS customer_document_number"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS customer_document_type"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS document_type"))
    bind.execute(text("ALTER TABLE ventas_orders ALTER COLUMN customer_id SET NOT NULL"))
