from __future__ import annotations

from sqlalchemy import text

revision = "0010"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS cfg_fiscal_onboarding (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                ruc VARCHAR(11) NOT NULL,
                sol_user VARCHAR(255) NOT NULL,
                secondary_user VARCHAR(255) NULL,
                status VARCHAR(16) NOT NULL,
                last_error_code VARCHAR(64) NULL,
                last_error_message TEXT NULL,
                started_at TIMESTAMPTZ NULL,
                completed_at TIMESTAMPTZ NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_cfg_fiscal_onboarding_tenant UNIQUE (tenant_id),
                CONSTRAINT ck_cfg_fiscal_onboarding_status
                    CHECK (status IN ('RUNNING', 'COMPLETED', 'FAILED'))
            )
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_cfg_fiscal_onboarding_tenant "
            "ON cfg_fiscal_onboarding (tenant_id)"
        )
    )


def downgrade(db) -> None:
    db.connection().execute(text("DROP TABLE IF EXISTS cfg_fiscal_onboarding"))
