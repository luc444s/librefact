"""Outbox for archiving fiscal artifacts in Cloudflare R2."""

from sqlalchemy import text

revision = "0020"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS fiscal_artifact_archives (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                entity_type VARCHAR(24) NOT NULL,
                entity_id VARCHAR(36) NOT NULL,
                environment VARCHAR(16) NOT NULL,
                issuer_ruc VARCHAR(11) NOT NULL,
                document_type VARCHAR(2) NOT NULL,
                series VARCHAR(4) NOT NULL,
                number INTEGER NOT NULL,
                artifact_kind VARCHAR(4) NOT NULL,
                source_path TEXT NOT NULL,
                source_hash VARCHAR(64) NOT NULL,
                source_size BIGINT NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
                attempt_count INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 8,
                available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                locked_by VARCHAR(128),
                locked_until TIMESTAMPTZ,
                bucket VARCHAR(255),
                object_key TEXT,
                etag VARCHAR(255),
                archived_size BIGINT,
                archived_at TIMESTAMPTZ,
                last_error_code VARCHAR(64),
                last_error_message TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT ck_faa_entity_type CHECK (
                    entity_type IN ('FISCAL_EMISSION', 'CREDIT_NOTE', 'DEBIT_NOTE')
                ),
                CONSTRAINT ck_faa_environment CHECK (environment IN ('BETA', 'PRODUCTION')),
                CONSTRAINT ck_faa_issuer_ruc CHECK (issuer_ruc ~ '^[0-9]{11}$'),
                CONSTRAINT ck_faa_document_type CHECK (document_type IN ('01', '03', '07', '08')),
                CONSTRAINT ck_faa_artifact_kind CHECK (artifact_kind IN ('PDF', 'XML', 'CDR')),
                CONSTRAINT ck_faa_status CHECK (
                    status IN (
                        'PENDING', 'RUNNING', 'RETRY_WAIT', 'ARCHIVED', 'FAILED', 'CANCELLED'
                    )
                ),
                CONSTRAINT uq_fiscal_artifact_archive
                    UNIQUE (tenant_id, entity_type, entity_id, artifact_kind)
            )
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_artifact_archives_claim "
            "ON fiscal_artifact_archives (status, available_at)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_artifact_archives_lease "
            "ON fiscal_artifact_archives (locked_until)"
        )
    )
    bind.execute(
        text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS pdf_path TEXT")
    )
    bind.execute(
        text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS pdf_hash VARCHAR(64)")
    )


def downgrade(db) -> None:
    bind = db.connection()
    active = bind.execute(
        text(
            "SELECT count(*) FROM fiscal_artifact_archives "
            "WHERE status IN ('PENDING', 'RUNNING', 'RETRY_WAIT')"
        )
    ).scalar()
    if active:
        raise RuntimeError(
            "Cannot remove fiscal_artifact_archives with active archive rows"
        )
    bind.execute(text("DROP TABLE IF EXISTS fiscal_artifact_archives"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS pdf_hash"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS pdf_path"))
