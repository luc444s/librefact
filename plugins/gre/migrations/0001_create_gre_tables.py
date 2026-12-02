from __future__ import annotations

from sqlalchemy import text

revision = "0001"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS gre_series (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                issuer_ruc VARCHAR(11) NOT NULL,
                environment VARCHAR(16) NOT NULL,
                document_type VARCHAR(2) NOT NULL,
                series VARCHAR(4) NOT NULL,
                next_number INTEGER NOT NULL DEFAULT 1,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_gre_series_identity UNIQUE (
                    tenant_id, issuer_ruc, environment, document_type, series
                ),
                CONSTRAINT ck_gre_series_issuer_ruc CHECK (issuer_ruc ~ '^[0-9]{11}$'),
                CONSTRAINT ck_gre_series_environment CHECK (environment IN ('BETA', 'PRODUCTION')),
                CONSTRAINT ck_gre_series_document_type CHECK (document_type IN ('09', '31')),
                CONSTRAINT ck_gre_series_series CHECK (series ~ '^[TV][0-9]{3}$'),
                CONSTRAINT ck_gre_series_next_number CHECK (next_number >= 1)
            )
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_gre_series_tenant "
            "ON gre_series (tenant_id)"
        )
    )
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS gre_documents (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                environment VARCHAR(16) NOT NULL,
                issuer_ruc VARCHAR(11) NOT NULL,
                document_type VARCHAR(2) NOT NULL DEFAULT '09',
                series VARCHAR(4) NOT NULL,
                number INTEGER NOT NULL,
                doc_status VARCHAR(16) NOT NULL DEFAULT 'DRAFT',
                transport_status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
                tax_status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
                idempotency_key VARCHAR(255) NOT NULL,
                snapshot_json TEXT NOT NULL,
                payload_hash VARCHAR(64) NOT NULL,
                ticket VARCHAR(128),
                attempt_count INTEGER NOT NULL DEFAULT 0,
                last_attempt_at TIMESTAMPTZ,
                xml_path TEXT,
                xml_hash VARCHAR(64),
                zip_path TEXT,
                zip_hash VARCHAR(64),
                cdr_path TEXT,
                cdr_hash VARCHAR(64),
                cdr_code VARCHAR(10),
                cdr_description TEXT,
                cdr_observations_json TEXT,
                response_json TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_gre_document_identity UNIQUE (
                    tenant_id, environment, issuer_ruc, document_type, series, number
                ),
                CONSTRAINT uq_gre_document_idempotency UNIQUE (
                    tenant_id, environment, idempotency_key
                ),
                CONSTRAINT ck_gre_document_issuer_ruc CHECK (issuer_ruc ~ '^[0-9]{11}$'),
                CONSTRAINT ck_gre_document_environment CHECK (environment IN ('BETA', 'PRODUCTION')),
                CONSTRAINT ck_gre_document_type CHECK (document_type IN ('09', '31')),
                CONSTRAINT ck_gre_document_series CHECK (series ~ '^[TV][0-9]{3}$'),
                CONSTRAINT ck_gre_document_number CHECK (number >= 1),
                CONSTRAINT ck_gre_document_doc_status CHECK (doc_status IN ('DRAFT', 'ISSUED', 'VOID')),
                CONSTRAINT ck_gre_document_transport_status CHECK (
                    transport_status IN (
                        'PENDING', 'SENDING', 'SENT', 'TIMEOUT', 'RECONCILING',
                        'DELIVERED', 'TRANSPORT_ERROR'
                    )
                ),
                CONSTRAINT ck_gre_document_tax_status CHECK (
                    tax_status IN (
                        'PENDING', 'ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS',
                        'REJECTED', 'UNKNOWN'
                    )
                )
            )
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_gre_documents_tenant "
            "ON gre_documents (tenant_id)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_gre_documents_environment "
            "ON gre_documents (environment)"
        )
    )


def downgrade(db) -> None:
    bind = db.connection()
    issued = bind.execute(text("SELECT count(*) FROM gre_documents")).scalar()
    if issued:
        raise RuntimeError(
            "No se puede eliminar el dominio GRE mientras existan guías emitidas; "
            "exporte o archive primero."
        )
    bind.execute(text("DROP TABLE IF EXISTS gre_documents"))
    bind.execute(text("DROP TABLE IF EXISTS gre_series"))
