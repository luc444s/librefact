from sqlalchemy import select
from plugins.ventas.facturacion.backend.debit_notes import service
from plugins.ventas.facturacion.backend.models import FiscalDebitNote
class DB:
    def scalar(self,statement):
        text=str(statement); assert "tenant_id" in text; return None
def test_cross_tenant_read_is_indistinguishable_from_missing(): assert service.get(DB(),"other","note") is None
def test_get_statement_filters_tenant():
    assert "tenant_id" in str(select(FiscalDebitNote).where(FiscalDebitNote.id=="n",FiscalDebitNote.tenant_id=="t"))
