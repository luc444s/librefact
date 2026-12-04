from sqlalchemy import text

revision = "0007"


def _constraints(bind, allow_boleta_debit: bool) -> None:
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_type"))
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_format"))
    debit_format = (
        "OR (document_type = 'NOTA_DEBITO' AND series ~ '^[FB][0-9]{3}$')"
        if allow_boleta_debit
        else "OR (document_type = 'NOTA_DEBITO' AND series ~ '^F[0-9]{3}$')"
    )
    bind.execute(
        text(
            """ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_type
            CHECK (document_type IN ('FACTURA','BOLETA','NOTA_VENTA','ORDEN_COMPRA','NOTA_CREDITO','NOTA_DEBITO'))"""
        )
    )
    bind.execute(
        text(
            f"""ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_format CHECK (
                (document_type='FACTURA' AND series ~ '^F[0-9]{{3}}$') OR
                (document_type='BOLETA' AND series ~ '^B[0-9]{{3}}$') OR
                (document_type='NOTA_VENTA' AND series ~ '^N[0-9]{{3}}$') OR
                (document_type='ORDEN_COMPRA' AND series='OC') OR
                (document_type='NOTA_CREDITO' AND series ~ '^[FB][0-9]{{3}}$')
                {debit_format}
            )"""
        )
    )


def _seed_boleta_note_series(bind, document_type: str, suffix: str) -> None:
    bind.execute(
        text(
            """
            INSERT INTO cfg_document_series
                (id, tenant_id, branch_id, document_type, series, initial_number,
                 next_number, is_default, is_active, created_by, created_at, updated_at)
            SELECT
                substr(md5(b.id || CAST(:suffix AS text)), 1, 8) || '-' ||
                substr(md5(b.id || CAST(:suffix AS text)), 9, 4) || '-' ||
                substr(md5(b.id || CAST(:suffix AS text)), 13, 4) || '-' ||
                substr(md5(b.id || CAST(:suffix AS text)), 17, 4) || '-' ||
                substr(md5(b.id || CAST(:suffix AS text)), 21, 12),
                b.tenant_id,
                b.branch_id,
                CAST(:document_type AS varchar),
                b.series,
                1, 1, FALSE, TRUE, b.created_by, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM cfg_document_series b
            WHERE b.document_type = 'BOLETA'
              AND b.is_active = TRUE
              AND b.series ~ '^B[0-9]{3}$'
              AND NOT EXISTS (
                  SELECT 1 FROM cfg_document_series d
                  WHERE d.tenant_id = b.tenant_id
                    AND d.document_type = CAST(:document_type AS varchar)
                    AND d.series = b.series
                    AND (
                        (d.branch_id IS NULL AND b.branch_id IS NULL)
                        OR d.branch_id = b.branch_id
                    )
              )
            """
        ),
        {"document_type": document_type, "suffix": suffix},
    )


def upgrade(db) -> None:
    bind = db.connection()
    _constraints(bind, True)
    # Seeded series are non-default: the F-series remains the default for the
    # existing "nota sobre factura" flow, while B-series becomes selectable
    # when the affected document is a boleta.
    _seed_boleta_note_series(bind, "NOTA_CREDITO", "-07-")
    _seed_boleta_note_series(bind, "NOTA_DEBITO", "-08-")


def downgrade(db) -> None:
    bind = db.connection()
    has_boleta_debit = bind.execute(
        text(
            "SELECT count(*) FROM cfg_document_series "
            "WHERE document_type='NOTA_DEBITO' AND series ~ '^B[0-9]{3}$'"
        )
    ).scalar()
    if has_boleta_debit:
        raise RuntimeError("Cannot remove boleta debit-note series")
    _constraints(bind, False)
