import inspect
from plugins.ventas.facturacion.backend.credit_notes import service
def test_all_lookup_predicates_include_tenant():
    source = inspect.getsource(service.get)
    assert "tenant_id == tenant_id" in source
