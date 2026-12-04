from sqlalchemy import text

revision = "0003"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT ck_fiscal_jobs_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_type CHECK (job_type IN ('GRE_TICKET_STATUS','CREDIT_NOTE_RECONCILIATION','DEBIT_NOTE_RECONCILIATION','INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION','ANNULMENT_TICKET_STATUS'))"))
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT ck_fiscal_jobs_entity_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_entity_type CHECK (entity_type IN ('GRE_DOCUMENT','CREDIT_NOTE','DEBIT_NOTE','FISCAL_EMISSION','FISCAL_ANNULMENT'))"))


def downgrade(db) -> None:
    bind = db.connection()
    if bind.execute(text("SELECT count(*) FROM fiscal_jobs WHERE job_type='ANNULMENT_TICKET_STATUS'")).scalar():
        raise RuntimeError("Drene o exporte jobs de anulaciones antes del downgrade")
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT ck_fiscal_jobs_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_type CHECK (job_type IN ('GRE_TICKET_STATUS','CREDIT_NOTE_RECONCILIATION','DEBIT_NOTE_RECONCILIATION','INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION'))"))
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT ck_fiscal_jobs_entity_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_entity_type CHECK (entity_type IN ('GRE_DOCUMENT','CREDIT_NOTE','DEBIT_NOTE','FISCAL_EMISSION'))"))
