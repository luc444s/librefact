from __future__ import annotations

from sqlalchemy import text

revision = "0011"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text("ALTER TABLE ventas_order_items ADD COLUMN IF NOT EXISTS description VARCHAR(255)")
    )


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE ventas_order_items DROP COLUMN IF EXISTS description"))
