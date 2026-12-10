from sqlalchemy import text

revision = "0001"


def upgrade(db) -> None:
    bind = db.connection()
    for statement in (
        """CREATE TABLE IF NOT EXISTS nubefact_integrations (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), issuer_ruc VARCHAR(11) NOT NULL, environment VARCHAR(16) NOT NULL, enabled BOOLEAN NOT NULL DEFAULT TRUE, rate_limit_per_minute INTEGER NOT NULL DEFAULT 60, compat_mode VARCHAR(24) NOT NULL DEFAULT 'legacy_permissive', created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT uq_nubefact_integration_tenant UNIQUE (tenant_id))""",
        """CREATE TABLE IF NOT EXISTS nubefact_tokens (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id), selector VARCHAR(16) NOT NULL, token_hash VARCHAR(64) NOT NULL, label VARCHAR(100), revoked_at TIMESTAMPTZ, last_used_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT uq_nubefact_token_selector UNIQUE (integration_id, selector))""",
        """CREATE TABLE IF NOT EXISTS nubefact_requests (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id), environment VARCHAR(16) NOT NULL, issuer_ruc VARCHAR(11) NOT NULL, operation VARCHAR(32) NOT NULL, sunat_type VARCHAR(2) NOT NULL, series VARCHAR(4) NOT NULL, number INTEGER NOT NULL, payload_hash VARCHAR(64) NOT NULL, payload_json TEXT NOT NULL, response_json TEXT NOT NULL, domain_kind VARCHAR(32), domain_id VARCHAR(36), transport_status VARCHAR(24) NOT NULL DEFAULT 'PREPARED', tax_status VARCHAR(32) NOT NULL DEFAULT 'PENDING', adapter_payload_json TEXT, adapter_response_json TEXT, xml_base64 TEXT, cdr_zip_base64 TEXT, cdr_code VARCHAR(16), cdr_description TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT uq_nubefact_fiscal_identity UNIQUE (tenant_id, environment, issuer_ruc, sunat_type, series, number))""",
        """CREATE TABLE IF NOT EXISTS nubefact_rate_windows (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id), window_start TIMESTAMPTZ NOT NULL, request_count INTEGER NOT NULL DEFAULT 0, CONSTRAINT uq_nubefact_rate_window UNIQUE (integration_id, window_start))""",
        """CREATE TABLE IF NOT EXISTS nubefact_audit (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id), token_id VARCHAR(36) REFERENCES nubefact_tokens(id), action VARCHAR(40) NOT NULL, outcome VARCHAR(16) NOT NULL, detail_json TEXT NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS nubefact_series_aliases (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id), document_type VARCHAR(24) NOT NULL, legacy_series VARCHAR(255) NOT NULL, canonical_series VARCHAR(4) NOT NULL, is_default BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT uq_nubefact_series_alias_identity UNIQUE (integration_id, document_type, legacy_series))""",
        """CREATE TABLE IF NOT EXISTS nubefact_external_identities (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL REFERENCES nubefact_integrations(id), environment VARCHAR(16) NOT NULL, document_type VARCHAR(8) NOT NULL, external_series VARCHAR(255) NOT NULL, external_number INTEGER NOT NULL, canonical_series VARCHAR(4) NOT NULL, canonical_number INTEGER NOT NULL, payload_hash VARCHAR(64) NOT NULL, response_json TEXT NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT uq_nubefact_external_identity UNIQUE (integration_id, environment, document_type, external_series, external_number))""",
    ):
        bind.execute(text(statement))


def downgrade(db) -> None:
    bind = db.connection()
    for table in ("nubefact_external_identities", "nubefact_series_aliases", "nubefact_audit", "nubefact_rate_windows", "nubefact_requests", "nubefact_tokens", "nubefact_integrations"):
        bind.execute(text(f"DROP TABLE IF EXISTS {table}"))
