from plugins.ventas.facturacion.backend.models import FiscalSequence
def test_sequence_key_separates_08_by_tenant_ruc_environment_and_series():
    unique=next(x for x in FiscalSequence.__table__.constraints if x.name=="uq_fiscal_sequence_key")
    assert [c.name for c in unique.columns]==["tenant_id","issuer_ruc","environment","document_type","series"]
