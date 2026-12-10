from sqlalchemy import text

revision = "0005"
down_revision = "0004"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE nubefact_integrations ALTER COLUMN compat_mode SET DEFAULT 'legacy_permissive'"))
    bind.execute(text("UPDATE nubefact_integrations SET compat_mode = 'legacy_permissive' WHERE compat_mode = 'strict'"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE nubefact_integrations ALTER COLUMN compat_mode SET DEFAULT 'strict'"))
