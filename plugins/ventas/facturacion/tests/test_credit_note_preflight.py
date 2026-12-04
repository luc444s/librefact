import inspect

from plugins.ventas.facturacion.backend.credit_notes import service


def test_preflight_runs_before_sequence_reservation():
    source = inspect.getsource(service.create)
    assert source.index("preflight(") < source.index("select(FiscalSequence)")


def test_preflight_is_validation_only():
    source = inspect.getsource(service.preflight)
    assert "db.add(" not in source
    assert "db.flush(" not in source
    assert "emit_document(" not in source
    assert "adapter_client.preflight()" in source
