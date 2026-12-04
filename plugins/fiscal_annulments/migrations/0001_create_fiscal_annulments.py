from sqlalchemy import text

revision = "0001"


def upgrade(db) -> None:
    db.connection().execute(text("""CREATE TABLE fiscal_annulments (
      id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
      original_document_id VARCHAR(36) NOT NULL REFERENCES fiscal_emissions(id), issuer_ruc VARCHAR(11) NOT NULL,
      environment VARCHAR(16) NOT NULL, provider VARCHAR(32) NOT NULL, communication_type VARCHAR(2) NOT NULL,
      generation_date DATE NOT NULL, sequence INTEGER NOT NULL, identifier VARCHAR(32) NOT NULL,
      original_document_type VARCHAR(2) NOT NULL, original_series VARCHAR(4) NOT NULL, original_number INTEGER NOT NULL,
      original_issued_at TIMESTAMPTZ NOT NULL, original_snapshot_hash VARCHAR(64) NOT NULL, original_snapshot_json TEXT NOT NULL,
      reason_code VARCHAR(8) NOT NULL, reason TEXT NOT NULL, normative_version VARCHAR(32) NOT NULL,
      idempotency_key VARCHAR(255) NOT NULL, request_hash VARCHAR(64) NOT NULL, correlation_id VARCHAR(36) NOT NULL,
      transport_status VARCHAR(16) NOT NULL, tax_status VARCHAR(32) NOT NULL,
      signed_xml_base64 TEXT, xml_hash VARCHAR(64), ticket VARCHAR(128), cdr_zip_base64 TEXT, cdr_hash VARCHAR(64),
      cdr_code VARCHAR(10), cdr_description TEXT, cdr_observations_json TEXT, response_json TEXT, sent_at TIMESTAMPTZ,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CONSTRAINT uq_fiscal_annulment_idempotency UNIQUE(tenant_id,environment,idempotency_key),
      CONSTRAINT uq_fiscal_annulment_identity UNIQUE(tenant_id,issuer_ruc,environment,communication_type,generation_date,sequence),
      CONSTRAINT ck_fiscal_annulment_type CHECK(communication_type IN ('RA','RC')),
      CONSTRAINT ck_fiscal_annulment_transport CHECK(transport_status IN ('PENDING','PREPARED','SENDING','SENT','TIMEOUT','ERROR')),
      CONSTRAINT ck_fiscal_annulment_tax CHECK(tax_status IN ('PENDING','ACCEPTED','ACCEPTED_WITH_OBSERVATIONS','REJECTED','UNKNOWN'))
    )"""))
    db.connection().execute(text("CREATE INDEX ix_fiscal_annulments_tenant_original ON fiscal_annulments(tenant_id,original_document_id)"))


def downgrade(db) -> None:
    bind = db.connection()
    if bind.execute(text("SELECT count(*) FROM fiscal_annulments")).scalar():
        raise RuntimeError("Exporte anulaciones, XML, tickets y CDR antes del downgrade")
    bind.execute(text("DROP TABLE fiscal_annulments"))
