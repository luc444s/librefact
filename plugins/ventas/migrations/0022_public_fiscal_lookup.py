"""Denormalized public lookup columns and indexes for fiscal documents.

Adds the minimum searchable columns to ``fiscal_emissions`` plus the indexes
used by the read-only public fiscal lookup service.  Legacy rows are
backfilled from ``request_payload`` tolerating null, invalid or incomplete
payloads without aborting the migration.
"""

from sqlalchemy import text

revision = "0022"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            "ALTER TABLE fiscal_emissions "
            "ADD COLUMN IF NOT EXISTS issuer_ruc VARCHAR(11)"
        )
    )
    bind.execute(
        text(
            "ALTER TABLE fiscal_emissions "
            "ADD COLUMN IF NOT EXISTS total_amount NUMERIC(14, 2)"
        )
    )
    bind.execute(
        text(
            """
            DO $$
            DECLARE
                row_data RECORD;
                payload jsonb;
                ruc_text TEXT;
                total_text TEXT;
                total_value NUMERIC;
            BEGIN
                FOR row_data IN
                    SELECT id, request_payload
                    FROM fiscal_emissions
                    WHERE request_payload IS NOT NULL
                LOOP
                    payload := NULL;
                    ruc_text := NULL;
                    total_value := NULL;
                    BEGIN
                        payload := row_data.request_payload::jsonb;
                    EXCEPTION WHEN others THEN
                        payload := NULL;
                    END;
                    IF payload IS NOT NULL AND jsonb_typeof(payload) = 'object' THEN
                        ruc_text := payload #>> '{issuer,ruc}';
                        IF ruc_text IS NOT NULL AND ruc_text !~ '^[0-9]{11}$' THEN
                            ruc_text := NULL;
                        END IF;
                        BEGIN
                            total_text := payload #>> '{totals,total}';
                            IF total_text IS NOT NULL
                               AND total_text ~ '^[0-9]+(\\.[0-9]+)?$' THEN
                                total_value := total_text::numeric;
                                IF total_value < 0 OR total_value >= 1000000000000 THEN
                                    total_value := NULL;
                                END IF;
                            END IF;
                        EXCEPTION WHEN others THEN
                            total_value := NULL;
                        END;
                    END IF;
                    UPDATE fiscal_emissions
                    SET issuer_ruc = ruc_text,
                        total_amount = total_value
                    WHERE id = row_data.id;
                END LOOP;
            END $$;
            """
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_emissions_public_lookup "
            "ON fiscal_emissions (issuer_ruc, document_series, document_number)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_artifact_archives_public_lookup "
            "ON fiscal_artifact_archives "
            "(tenant_id, entity_type, entity_id, artifact_kind) "
            "WHERE status = 'ARCHIVED'"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_credit_notes_public_lookup "
            "ON fiscal_credit_notes (issuer_ruc, series, number)"
        )
    )
    bind.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_fiscal_debit_notes_public_lookup "
            "ON fiscal_debit_notes (issuer_ruc, series, number)"
        )
    )


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(text("DROP INDEX IF EXISTS ix_fiscal_debit_notes_public_lookup"))
    bind.execute(text("DROP INDEX IF EXISTS ix_fiscal_credit_notes_public_lookup"))
    bind.execute(text("DROP INDEX IF EXISTS ix_fiscal_artifact_archives_public_lookup"))
    bind.execute(text("DROP INDEX IF EXISTS ix_fiscal_emissions_public_lookup"))
    bind.execute(
        text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS total_amount")
    )
    bind.execute(
        text("ALTER TABLE fiscal_emissions DROP COLUMN IF EXISTS issuer_ruc")
    )
