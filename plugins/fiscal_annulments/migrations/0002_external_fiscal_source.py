from sqlalchemy import text

revision = "0002"
down_revision = "0001"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_annulments ALTER COLUMN original_document_id DROP NOT NULL"))
    bind.execute(text("ALTER TABLE fiscal_annulments ADD COLUMN IF NOT EXISTS external_document_id VARCHAR(36)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_annulments_external_document_id ON fiscal_annulments (external_document_id)"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("DROP INDEX IF EXISTS ix_fiscal_annulments_external_document_id"))
    bind.execute(text("ALTER TABLE fiscal_annulments DROP COLUMN IF EXISTS external_document_id"))
