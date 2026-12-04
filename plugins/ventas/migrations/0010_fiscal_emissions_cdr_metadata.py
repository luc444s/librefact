from __future__ import annotations

from sqlalchemy import text

revision = "0010"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_zip_path TEXT"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_zip_hash VARCHAR(64)"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_zip_size INTEGER"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_response_code VARCHAR(10)"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_description TEXT"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_observations_json TEXT"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS cdr_saved_at TIMESTAMP WITH TIME ZONE"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_saved_at"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_observations_json"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_description"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_response_code"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_zip_size"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_zip_hash"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS cdr_zip_path"))
