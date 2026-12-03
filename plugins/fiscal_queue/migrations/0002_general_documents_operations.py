from sqlalchemy import text

revision = "0002"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_type CHECK (job_type IN ('GRE_TICKET_STATUS','CREDIT_NOTE_RECONCILIATION','DEBIT_NOTE_RECONCILIATION','INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION'))"))
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_entity_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_entity_type CHECK (entity_type IN ('GRE_DOCUMENT','CREDIT_NOTE','DEBIT_NOTE','FISCAL_EMISSION'))"))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_job_actions (id VARCHAR(36) PRIMARY KEY, job_id VARCHAR(36) NOT NULL REFERENCES fiscal_jobs(id), tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), actor_id VARCHAR(128) NOT NULL, action VARCHAR(24) NOT NULL, reason TEXT NOT NULL, previous_status VARCHAR(16) NOT NULL, new_status VARCHAR(16) NOT NULL, correlation_id VARCHAR(36) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())"""))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_job_actions_tenant_job ON fiscal_job_actions(tenant_id, job_id, created_at)"))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_job_archives (id VARCHAR(36) PRIMARY KEY, source_job_id VARCHAR(36) NOT NULL UNIQUE, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), job_type VARCHAR(32) NOT NULL, entity_type VARCHAR(24) NOT NULL, entity_id VARCHAR(36) NOT NULL, final_status VARCHAR(16) NOT NULL, attempt_count INTEGER NOT NULL, payload_hash VARCHAR(64) NOT NULL, correlation_id VARCHAR(36), created_at TIMESTAMPTZ NOT NULL, completed_at TIMESTAMPTZ, archived_at TIMESTAMPTZ NOT NULL DEFAULT now())"""))


def downgrade(db) -> None:
    bind = db.connection()
    if bind.execute(text("SELECT count(*) FROM fiscal_job_actions")).scalar() or bind.execute(text("SELECT count(*) FROM fiscal_job_archives")).scalar() or bind.execute(text("SELECT count(*) FROM fiscal_jobs WHERE job_type IN ('INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION')")).scalar():
        raise RuntimeError("Exporte el historial de A.SPEC 0067 antes del downgrade")
    bind.execute(text("DROP TABLE fiscal_job_archives"))
    bind.execute(text("DROP TABLE fiscal_job_actions"))
