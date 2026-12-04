from plugins.ventas.facturacion.backend.models import FiscalSequence


def test_fiscal_sequence_has_complete_isolation_key():
    unique = next(item for item in FiscalSequence.__table__.constraints if item.name == "uq_fiscal_sequence_key")
    assert [column.name for column in unique.columns] == [
        "tenant_id", "issuer_ruc", "environment", "document_type", "series"
    ]


def test_series_is_alphanumeric():
    assert str(FiscalSequence.__table__.c.series.type) == "VARCHAR(4)"
