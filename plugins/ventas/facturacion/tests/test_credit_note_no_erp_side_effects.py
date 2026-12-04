import inspect
from plugins.ventas.facturacion.backend.credit_notes import service
def test_domain_has_no_erp_imports():
    source = inspect.getsource(service)
    for forbidden in ("plugins.stock", "plugins.crm", "accounts_receivable", "cash_"):
        assert forbidden not in source
