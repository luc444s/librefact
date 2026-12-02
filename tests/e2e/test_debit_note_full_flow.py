"""Local vertical contract without contacting SUNAT."""
from decimal import Decimal
from plugins.ventas.facturacion.backend.debit_notes.calculation import distribute
from plugins.ventas.facturacion.backend.debit_notes.catalog import reason_rule
from plugins.ventas.facturacion.backend.debit_notes.schemas import DebitNoteCreate
from plugins.ventas.facturacion.backend.models import FiscalDebitNote,FiscalSequence
def test_invoice_snapshot_to_debit_note_contract():
    request=DebitNoteCreate(affected_document_id="emission-1",series="F001",reason_code="02",reason="AUMENTO EN EL VALOR",amount="11.80")
    lines=distribute(request.amount,[{"id":"line-1","total":"118.00","tax_rate":"18"}])
    assert reason_rule(request.reason_code)[1]=="GLOBAL_OR_LINES"
    assert lines[0]["taxable"]==Decimal("10.00") and lines[0]["igv"]==Decimal("1.80")
    assert FiscalDebitNote.__table__.c.document_type.default.arg=="08"
    sequence_key=next(x for x in FiscalSequence.__table__.constraints if x.name=="uq_fiscal_sequence_key")
    assert "environment" in [x.name for x in sequence_key.columns]
def test_local_flow_has_independent_storage_and_no_erp_model():
    from plugins.ventas.facturacion.backend.debit_notes import service
    assert "storage/sunat/debit-notes" in __import__("inspect").getsource(service._save)
    assert FiscalDebitNote.__tablename__!="ventas_orders"
