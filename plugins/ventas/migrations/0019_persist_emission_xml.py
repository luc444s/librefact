"""Persist signed invoice XML metadata before transport."""

from sqlalchemy import text

revision = "0019"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS xml_path TEXT"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS xml_size INTEGER"))
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS xml_saved_at TIMESTAMP WITH TIME ZONE"))


def downgrade(db) -> None:
    # Files are deliberately preserved when metadata columns are removed.
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS xml_saved_at"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS xml_size"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS xml_path"))
