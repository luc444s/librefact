from __future__ import annotations

from sqlalchemy import text

revision = "0008"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS fiscal_emissions (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                order_id VARCHAR(36) NOT NULL REFERENCES ventas_orders(id),
                document_type VARCHAR(20) NOT NULL,
                document_series VARCHAR(4) NOT NULL,
                document_number INTEGER NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
                sunat_code VARCHAR(10),
                sunat_description TEXT,
                sunat_notes TEXT,
                sunat_error_code VARCHAR(10),
                sunat_error_message TEXT,
                xml_filename VARCHAR(255),
                xml_signed_hash VARCHAR(64),
                cdr_zip_base64 TEXT,
                request_payload TEXT,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                last_attempt_at TIMESTAMP WITH TIME ZONE,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
                updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
                UNIQUE (tenant_id, document_series, document_number)
            )
            """
        )
    )
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_emissions_tenant_id ON fiscal_emissions (tenant_id)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_emissions_order_id ON fiscal_emissions (order_id)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_emissions_status ON fiscal_emissions (status)"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("DROP TABLE IF EXISTS fiscal_emissions"))
