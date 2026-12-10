from sqlalchemy import text

revision = "0004"
down_revision = "0003"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE nubefact_integrations ADD COLUMN IF NOT EXISTS compat_mode VARCHAR(24) NOT NULL DEFAULT 'legacy_permissive'"))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS nubefact_series_aliases (
        id VARCHAR(36) PRIMARY KEY,
        integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id),
        document_type VARCHAR(24) NOT NULL,
        legacy_series VARCHAR(255) NOT NULL,
        canonical_series VARCHAR(4) NOT NULL,
        is_default BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT uq_nubefact_series_alias_identity UNIQUE (integration_id, document_type, legacy_series)
    )"""))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS nubefact_external_identities (
        id VARCHAR(36) PRIMARY KEY,
        integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id),
        environment VARCHAR(16) NOT NULL,
        document_type VARCHAR(8) NOT NULL,
        external_series VARCHAR(255) NOT NULL,
        external_number INTEGER NOT NULL,
        canonical_series VARCHAR(4) NOT NULL,
        canonical_number INTEGER NOT NULL,
        payload_hash VARCHAR(64) NOT NULL,
        response_json TEXT NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT uq_nubefact_external_identity UNIQUE
          (integration_id, environment, document_type, external_series, external_number)
    )"""))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("DROP TABLE IF EXISTS nubefact_external_identities"))
    bind.execute(text("DROP TABLE IF EXISTS nubefact_series_aliases"))
    bind.execute(text("ALTER TABLE nubefact_integrations DROP COLUMN IF EXISTS compat_mode"))
