from __future__ import annotations

from sqlalchemy import text

revision = "0007"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS document_series_id VARCHAR(36) REFERENCES cfg_document_series(id)"))
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS document_series VARCHAR(4)"))
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS document_number INTEGER"))
    bind.execute(text("ALTER TABLE ventas_orders ADD COLUMN IF NOT EXISTS document_full_number VARCHAR(20)"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS document_full_number"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS document_number"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS document_series"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS document_series_id"))
