from __future__ import annotations

from sqlalchemy import text

revision = "0004"


_FOREIGN_KEYS = (
    (
        "fk_ventas_orders_tenant_id",
        "ventas_orders",
        "tenant_id",
        "tenants",
        "id",
        "",
    ),
    (
        "fk_ventas_orders_customer_id",
        "ventas_orders",
        "customer_id",
        "crm_customers",
        "id",
        "",
    ),
    (
        "fk_ventas_orders_source_quote_id",
        "ventas_orders",
        "source_quote_id",
        "ventas_quote_drafts",
        "id",
        "",
    ),
    (
        "fk_ventas_orders_created_by",
        "ventas_orders",
        "created_by",
        "users",
        "id",
        "",
    ),
    (
        "fk_ventas_order_events_order_id",
        "ventas_order_events",
        "order_id",
        "ventas_orders",
        "id",
        "ON DELETE CASCADE",
    ),
    (
        "fk_ventas_order_events_user_id",
        "ventas_order_events",
        "user_id",
        "users",
        "id",
        "",
    ),
    (
        "fk_ventas_order_items_order_id",
        "ventas_order_items",
        "order_id",
        "ventas_orders",
        "id",
        "ON DELETE CASCADE",
    ),
)


def upgrade(db) -> None:
    bind = db.connection()
    for name, table, column, target_table, target_column, on_delete in _FOREIGN_KEYS:
        bind.execute(
            text(
                f"""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_constraint WHERE conname = '{name}'
                    ) THEN
                        ALTER TABLE {table}
                        ADD CONSTRAINT {name}
                        FOREIGN KEY ({column}) REFERENCES {target_table} ({target_column}) {on_delete};
                    END IF;
                END $$;
                """
            )
        )


def downgrade(db) -> None:
    bind = db.connection()
    for name, table, *_ in reversed(_FOREIGN_KEYS):
        bind.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}"))
