from plugins.ventas.facturacion.backend.debit_notes import service
from plugins.ventas.facturacion.tests.debit_note_helpers import accepted_result,note
class DB:
    def flush(self): pass
def test_reconciliation_consults_and_never_emits(monkeypatch,tmp_path):
    monkeypatch.setattr(service,"ROOT",tmp_path); value=note(id="n",tenant_id="t",tax_status="UNKNOWN")
    monkeypatch.setattr(service,"get",lambda *args:value); called={"consult":0,"emit":0}
    monkeypatch.setattr(service.adapter_client,"reconcile_document",lambda payload:(called.__setitem__("consult",1) or accepted_result()))
    monkeypatch.setattr(service.adapter_client,"emit_document",lambda payload:called.__setitem__("emit",1))
    result=service.reconcile(DB(),"t","n"); assert result.tax_status=="ACCEPTED" and called=={"consult":1,"emit":0}
