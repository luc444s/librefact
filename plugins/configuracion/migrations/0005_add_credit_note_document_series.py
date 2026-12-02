from sqlalchemy import text

revision = "0005"


def _constraints(bind, include_credit_note: bool) -> None:
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_type"))
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_format"))
    note_type = ", 'NOTA_CREDITO'" if include_credit_note else ""
    note_format = "OR (document_type = 'NOTA_CREDITO' AND series ~ '^[FB][0-9]{3}$')" if include_credit_note else ""
    bind.execute(text(f"""ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_type
        CHECK (document_type IN ('FACTURA', 'BOLETA', 'NOTA_VENTA', 'ORDEN_COMPRA'{note_type}))"""))
    bind.execute(text(f"""ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_format CHECK (
        (document_type = 'FACTURA' AND series ~ '^F[0-9]{{3}}$') OR
        (document_type = 'BOLETA' AND series ~ '^B[0-9]{{3}}$') OR
        (document_type = 'NOTA_VENTA' AND series ~ '^N[0-9]{{3}}$') OR
        (document_type = 'ORDEN_COMPRA' AND series ~ '^OC$')
        {note_format})"""))


def upgrade(db) -> None:
    _constraints(db.connection(), True)


def downgrade(db) -> None:
    bind = db.connection()
    if bind.execute(text("SELECT count(*) FROM cfg_document_series WHERE document_type = 'NOTA_CREDITO'")).scalar():
        raise RuntimeError("Cannot remove configured credit-note series")
    _constraints(bind, False)
