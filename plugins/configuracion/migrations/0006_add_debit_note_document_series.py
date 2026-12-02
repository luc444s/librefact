from sqlalchemy import text
revision = "0006"
def _constraints(bind, include_debit: bool):
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_type"))
    bind.execute(text("ALTER TABLE cfg_document_series DROP CONSTRAINT IF EXISTS ck_cfg_document_series_format"))
    debit_type=", 'NOTA_DEBITO'" if include_debit else ""; debit_format="OR (document_type = 'NOTA_DEBITO' AND series ~ '^F[0-9]{3}$')" if include_debit else ""
    bind.execute(text(f"""ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_type CHECK (document_type IN ('FACTURA','BOLETA','NOTA_VENTA','ORDEN_COMPRA','NOTA_CREDITO'{debit_type}))"""))
    bind.execute(text(f"""ALTER TABLE cfg_document_series ADD CONSTRAINT ck_cfg_document_series_format CHECK ((document_type='FACTURA' AND series ~ '^F[0-9]{{3}}$') OR (document_type='BOLETA' AND series ~ '^B[0-9]{{3}}$') OR (document_type='NOTA_VENTA' AND series ~ '^N[0-9]{{3}}$') OR (document_type='ORDEN_COMPRA' AND series='OC') OR (document_type='NOTA_CREDITO' AND series ~ '^[FB][0-9]{{3}}$') {debit_format})"""))
def upgrade(db):
    bind=db.connection(); _constraints(bind,True)
    # Bootstrap one explicit active 08 series from each tenant's active invoice
    # series. It has an independent fiscal sequence despite sharing the label.
    bind.execute(text("""INSERT INTO cfg_document_series (id,tenant_id,branch_id,document_type,series,initial_number,next_number,is_default,is_active,created_by,created_at,updated_at)
      SELECT substr(md5(i.id || '-08'),1,8)||'-'||substr(md5(i.id || '-08'),9,4)||'-'||substr(md5(i.id || '-08'),13,4)||'-'||substr(md5(i.id || '-08'),17,4)||'-'||substr(md5(i.id || '-08'),21,12),i.tenant_id,i.branch_id,'NOTA_DEBITO',i.series,1,1,true,true,i.created_by,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
      FROM cfg_document_series i WHERE i.document_type='FACTURA' AND i.is_active=true
      AND NOT EXISTS (SELECT 1 FROM cfg_document_series d WHERE d.tenant_id=i.tenant_id AND d.document_type='NOTA_DEBITO' AND d.series=i.series)
      AND i.id=(SELECT min(i2.id) FROM cfg_document_series i2 WHERE i2.tenant_id=i.tenant_id AND i2.document_type='FACTURA' AND i2.is_active=true)"""))
def downgrade(db):
    bind=db.connection()
    if bind.execute(text("SELECT count(*) FROM cfg_document_series WHERE document_type='NOTA_DEBITO'")).scalar(): raise RuntimeError("Cannot remove configured debit-note series")
    _constraints(bind,False)
