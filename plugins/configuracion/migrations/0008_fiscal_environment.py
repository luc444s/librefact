from sqlalchemy import text

revision = "0008"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("""
        CREATE TABLE IF NOT EXISTS cfg_fiscal_environment (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
            environment VARCHAR(16) NOT NULL DEFAULT 'BETA',
            updated_by VARCHAR(36) NULL REFERENCES users(id),
            production_confirmed_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_cfg_fiscal_environment_tenant UNIQUE (tenant_id),
            CONSTRAINT ck_cfg_fiscal_environment_value CHECK (environment IN ('BETA','PRODUCTION'))
        )
    """))
    bind.execute(text("""
        INSERT INTO cfg_fiscal_environment (id, tenant_id, environment)
        SELECT substr(md5(t.id || '-fiscal-environment'), 1, 8) || '-' ||
               substr(md5(t.id || '-fiscal-environment'), 9, 4) || '-' ||
               substr(md5(t.id || '-fiscal-environment'), 13, 4) || '-' ||
               substr(md5(t.id || '-fiscal-environment'), 17, 4) || '-' ||
               substr(md5(t.id || '-fiscal-environment'), 21, 12),
               t.id, 'BETA'
        FROM tenants t
        ON CONFLICT (tenant_id) DO NOTHING
    """))
    bind.execute(text("""
        DO $$ BEGIN
            IF to_regclass('public.nubefact_integrations') IS NOT NULL THEN
                UPDATE nubefact_integrations ni SET environment = c.environment
                FROM cfg_fiscal_environment c
                WHERE c.tenant_id = ni.tenant_id AND ni.environment <> c.environment;
            END IF;
        END $$
    """))


def downgrade(db) -> None:
    db.connection().execute(text("DROP TABLE IF EXISTS cfg_fiscal_environment"))
