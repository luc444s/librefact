from __future__ import annotations

from sqlalchemy import text

revision = "0001"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS fiscal_jobs (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                environment VARCHAR(16) NOT NULL,
                issuer_ruc VARCHAR(11) NOT NULL,
                job_type VARCHAR(32) NOT NULL,
                entity_type VARCHAR(24) NOT NULL,
                entity_id VARCHAR(36) NOT NULL,
                deduplication_key VARCHAR(255) NOT NULL,
                payload_version INTEGER NOT NULL DEFAULT 1,
                payload_json JSONB NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
                priority SMALLINT NOT NULL DEFAULT 10,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 8,
                available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                locked_by VARCHAR(128),
                locked_at TIMESTAMPTZ,
                locked_until TIMESTAMPTZ,
                last_error_code VARCHAR(64),
                last_error_message TEXT,
                correlation_id VARCHAR(36),
                event_log_id VARCHAR(36),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                completed_at TIMESTAMPTZ,
                CONSTRAINT ck_fiscal_jobs_status CHECK (
                    status IN (
                        'PENDING', 'RUNNING', 'RETRY_WAIT', 'COMPLETED',
                        'CANCELLED', 'DEAD', 'MANUAL_REVIEW'
                    )
                ),
                CONSTRAINT ck_fiscal_jobs_type CHECK (
                    job_type IN (
                        'GRE_TICKET_STATUS', 'CREDIT_NOTE_RECONCILIATION',
                        'DEBIT_NOTE_RECONCILIATION'
                    )
                ),
                CONSTRAINT ck_fiscal_jobs_entity_type CHECK (
                    entity_type IN ('GRE_DOCUMENT', 'CREDIT_NOTE', 'DEBIT_NOTE')
                ),
                CONSTRAINT ck_fiscal_jobs_environment CHECK (
                    environment IN ('BETA', 'PRODUCTION')
                ),
                CONSTRAINT ck_fiscal_jobs_issuer_ruc CHECK (
                    issuer_ruc ~ '^[0-9]{11}$'
                ),
                CONSTRAINT ck_fiscal_jobs_attempts CHECK (attempt_count >= 0),
                CONSTRAINT ck_fiscal_jobs_max_attempts CHECK (max_attempts >= 1),
                CONSTRAINT ck_fiscal_jobs_payload_version CHECK (payload_version >= 1)
            )
            """
        )
    )
    bind.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_fiscal_jobs_active
            ON fiscal_jobs (tenant_id, job_type, entity_type, entity_id)
            WHERE status IN ('PENDING', 'RUNNING', 'RETRY_WAIT')
            """
        )
    )
    bind.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_fiscal_jobs_claim
            ON fiscal_jobs (status, available_at, priority DESC, created_at)
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_jobs_lease "
            "ON fiscal_jobs (locked_until)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_jobs_tenant "
            "ON fiscal_jobs (tenant_id)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_jobs_entity "
            "ON fiscal_jobs (entity_type, entity_id)"
        )
    )
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS fiscal_job_attempts (
                id VARCHAR(36) PRIMARY KEY,
                job_id VARCHAR(36) NOT NULL
                    REFERENCES fiscal_jobs(id) ON DELETE CASCADE,
                attempt_number INTEGER NOT NULL,
                instance_id VARCHAR(128) NOT NULL,
                started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                finished_at TIMESTAMPTZ,
                outcome VARCHAR(16),
                error_code VARCHAR(64),
                error_message TEXT,
                retry_after_seconds INTEGER,
                next_attempt_at TIMESTAMPTZ,
                correlation_id VARCHAR(36),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT ck_fiscal_job_attempts_outcome CHECK (
                    outcome IS NULL OR outcome IN (
                        'completed', 'retry', 'manual_review', 'cancelled',
                        'lease_expired', 'released'
                    )
                ),
                CONSTRAINT ck_fiscal_job_attempts_number CHECK (attempt_number >= 1)
            )
            """
        )
    )
    bind.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_fiscal_job_attempts_job
            ON fiscal_job_attempts (job_id, started_at)
            """
        )
    )


def downgrade(db) -> None:
    bind = db.connection()
    jobs = bind.execute(text("SELECT count(*) FROM fiscal_jobs")).scalar()
    attempts = bind.execute(text("SELECT count(*) FROM fiscal_job_attempts")).scalar()
    if jobs or attempts:
        raise RuntimeError(
            "No se puede eliminar fiscal_queue mientras exista historial de "
            "trabajos fiscales; exporte o audite primero."
        )
    bind.execute(text("DROP TABLE IF EXISTS fiscal_job_attempts"))
    bind.execute(text("DROP TABLE IF EXISTS fiscal_jobs"))
