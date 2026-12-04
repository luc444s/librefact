from __future__ import annotations

from sqlalchemy import text

revision = "0013"


def upgrade(db) -> None:
    bind = db.connection()

    bind.execute(
        text(
            "DELETE FROM event_outbox "
            "WHERE event_name LIKE 'ventas.quote.%' AND status = 'pending'"
        )
    )
    bind.execute(
        text(
            "DELETE FROM role_permissions WHERE permission_id IN ("
            "SELECT id FROM permissions WHERE name LIKE 'ventas.quote.%'"
            ")"
        )
    )
    bind.execute(text("DELETE FROM permissions WHERE name LIKE 'ventas.quote.%'"))

    bind.execute(
        text(
            "ALTER TABLE ventas_orders "
            "DROP CONSTRAINT IF EXISTS fk_ventas_orders_source_quote_id"
        )
    )
    bind.execute(text("DROP INDEX IF EXISTS uq_ventas_orders_tenant_source_quote_id"))
    bind.execute(text("DROP INDEX IF EXISTS ix_ventas_orders_source_quote_id"))
    bind.execute(text("ALTER TABLE ventas_orders DROP COLUMN IF EXISTS source_quote_id"))
    bind.execute(text("DROP TABLE IF EXISTS ventas_quote_items"))
    bind.execute(text("DROP TABLE IF EXISTS ventas_quote_drafts"))


def downgrade(db) -> None:
    raise RuntimeError("0013 permanently removes the unused sales quote feature")
