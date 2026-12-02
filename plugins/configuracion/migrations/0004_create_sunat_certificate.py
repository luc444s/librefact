from __future__ import annotations

from sqlalchemy import text

revision = "0004"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS cfg_sunat_certificate (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                ruc VARCHAR(11) NOT NULL,
                subject TEXT NOT NULL,
                issuer TEXT NOT NULL,
                serial VARCHAR(128) NOT NULL,
                not_before TIMESTAMPTZ NOT NULL,
                not_after TIMESTAMPTZ NOT NULL,
                fingerprint_sha256 VARCHAR(64) NOT NULL,
                filename VARCHAR(255) NOT NULL,
                sol_user VARCHAR(255) NOT NULL,
                previous_ruc VARCHAR(11),
                uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_cfg_sunat_certificate_tenant UNIQUE (tenant_id),
                CONSTRAINT uq_cfg_sunat_certificate_ruc UNIQUE (ruc),
                CONSTRAINT ck_cfg_sunat_certificate_ruc CHECK (ruc ~ '^[0-9]{11}$'),
                CONSTRAINT ck_cfg_sunat_certificate_previous_ruc CHECK (
                    previous_ruc IS NULL OR previous_ruc ~ '^[0-9]{11}$'
                )
            )
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_cfg_sunat_certificate_tenant "
            "ON cfg_sunat_certificate (tenant_id)"
        )
    )


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("DROP TABLE IF EXISTS cfg_sunat_certificate"))
