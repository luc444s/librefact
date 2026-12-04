from __future__ import annotations

from sqlalchemy import text

revision = "0005"


_COLUMNS = (
    ("ventas_orders", "created_at"),
    ("ventas_orders", "updated_at"),
    ("ventas_order_events", "created_at"),
)


def upgrade(db) -> None:
    bind = db.connection()
    for table, column in _COLUMNS:
        bind.execute(text(f"UPDATE {table} SET {column} = CURRENT_TIMESTAMP WHERE {column} IS NULL"))
        bind.execute(
            text(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = '{table}'
                          AND column_name = '{column}'
                          AND data_type = 'timestamp without time zone'
                    ) THEN
                        ALTER TABLE {table}
                        ALTER COLUMN {column} TYPE TIMESTAMPTZ
                        USING {column} AT TIME ZONE 'UTC';
                    END IF;
                END $$;
                """
            )
        )
        bind.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} SET DEFAULT CURRENT_TIMESTAMP"))
        bind.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} SET NOT NULL"))


def downgrade(db) -> None:
    bind = db.connection()
    for table, column in _COLUMNS:
        bind.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} DROP NOT NULL"))
        bind.execute(
            text(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = '{table}'
                          AND column_name = '{column}'
                          AND data_type = 'timestamp with time zone'
                    ) THEN
                        ALTER TABLE {table}
                        ALTER COLUMN {column} TYPE TIMESTAMP
                        USING {column} AT TIME ZONE 'UTC';
                    END IF;
                END $$;
                """
            )
        )
        bind.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} SET DEFAULT CURRENT_TIMESTAMP"))
