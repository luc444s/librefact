import inspect
from plugins.ventas.facturacion.backend.credit_notes import service
def test_service_reads_immutable_emission_snapshot_not_catalogs():
    source = inspect.getsource(service)
    assert "emission.request_payload" in source
    assert "SalesOrder" not in source and "sales_mapper" not in source
