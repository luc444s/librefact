from sqlalchemy import text

revision = "0004"
down_revision = "0003"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_entity_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_type CHECK (job_type IN ('GRE_TICKET_STATUS','CREDIT_NOTE_RECONCILIATION','DEBIT_NOTE_RECONCILIATION','INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION','ANNULMENT_TICKET_STATUS','EXTERNAL_DOCUMENT_RECONCILIATION'))"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_entity_type CHECK (entity_type IN ('GRE_DOCUMENT','CREDIT_NOTE','DEBIT_NOTE','FISCAL_EMISSION','FISCAL_ANNULMENT','NUBEFACT_REQUEST'))"))


def downgrade(db) -> None:
    bind = db.connection()
    incompatible = bind.execute(text("""
        SELECT count(*) FROM fiscal_jobs
        WHERE job_type = 'EXTERNAL_DOCUMENT_RECONCILIATION'
           OR entity_type = 'NUBEFACT_REQUEST'
    """)).scalar()
    if incompatible:
        raise RuntimeError(
            "Drene o exporte jobs EXTERNAL_DOCUMENT_RECONCILIATION/NUBEFACT_REQUEST "
            "antes del downgrade"
        )
    # DDL participates in the migration transaction on PostgreSQL.  Validate
    # before replacing either constraint, so an incompatible queue is left
    # completely untouched.
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs DROP CONSTRAINT IF EXISTS ck_fiscal_jobs_entity_type"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_type CHECK (job_type IN ('GRE_TICKET_STATUS','CREDIT_NOTE_RECONCILIATION','DEBIT_NOTE_RECONCILIATION','INVOICE_RECONCILIATION','RECEIPT_RECONCILIATION','ANNULMENT_TICKET_STATUS'))"))
    bind.execute(text("ALTER TABLE fiscal_jobs ADD CONSTRAINT ck_fiscal_jobs_entity_type CHECK (entity_type IN ('GRE_DOCUMENT','CREDIT_NOTE','DEBIT_NOTE','FISCAL_EMISSION','FISCAL_ANNULMENT'))"))
