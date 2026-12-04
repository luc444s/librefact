from sqlalchemy import text

revision = "0014"


def upgrade(db):
    bind = db.connection()
    bind.execute(text("ALTER TABLE fiscal_emissions ADD COLUMN IF NOT EXISTS environment VARCHAR(16)"))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_sequences (
      id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), issuer_ruc VARCHAR(11) NOT NULL,
      environment VARCHAR(16) NOT NULL, document_type VARCHAR(2) NOT NULL, series VARCHAR(4) NOT NULL, next_number INTEGER NOT NULL DEFAULT 1,
      CONSTRAINT uq_fiscal_sequence_key UNIQUE (tenant_id, issuer_ruc, environment, document_type, series))"""))
    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_credit_notes (
      id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), affected_emission_id VARCHAR(36) NOT NULL REFERENCES fiscal_emissions(id),
      environment VARCHAR(16) NOT NULL, issuer_ruc VARCHAR(11) NOT NULL, document_type VARCHAR(2) NOT NULL DEFAULT '07', series VARCHAR(4) NOT NULL, number INTEGER NOT NULL,
      currency VARCHAR(3) NOT NULL, reason_code VARCHAR(2) NOT NULL, reason TEXT NOT NULL, affected_document_type VARCHAR(2) NOT NULL, affected_series VARCHAR(4) NOT NULL,
      affected_number INTEGER NOT NULL, total NUMERIC(14,2) NOT NULL, snapshot_json TEXT NOT NULL, payload_hash VARCHAR(64) NOT NULL, idempotency_key VARCHAR(255) NOT NULL,
      transport_status VARCHAR(24) NOT NULL, tax_status VARCHAR(32) NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
      xml_path TEXT, xml_hash VARCHAR(64), pdf_path TEXT, pdf_hash VARCHAR(64), cdr_path TEXT, cdr_hash VARCHAR(64), cdr_code VARCHAR(10), response_json TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      CONSTRAINT uq_credit_note_identity UNIQUE (tenant_id, environment, issuer_ruc, series, number),
      CONSTRAINT uq_credit_note_idempotency UNIQUE (tenant_id, environment, idempotency_key))"""))


def downgrade(db):
    bind = db.connection()
    if bind.execute(text("SELECT count(*) FROM fiscal_credit_notes")).scalar():
        raise RuntimeError("Cannot remove issued fiscal credit notes")
    bind.execute(text("DROP TABLE fiscal_credit_notes"))
    bind.execute(text("DROP TABLE fiscal_sequences"))
    bind.execute(text("ALTER TABLE fiscal_emissions DROP COLUMN environment"))
