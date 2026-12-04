from datetime import UTC,datetime
from plugins.ventas.facturacion.backend.debit_notes import service
from plugins.ventas.facturacion.backend.debit_notes.schemas import DebitNoteCreate,DebitNoteRead
from plugins.ventas.facturacion.backend.models import FiscalDebitNote
from plugins.ventas.facturacion.tests.debit_note_helpers import accepted_result
def test_api_input_requires_exactly_one_modality():
    base=dict(affected_document_id="e",series="F001",reason_code="02",reason="AUMENTO")
    for values in (base,{**base,"amount":"1","lines":[{"source_item_id":"i","amount":"1"}]}):
        try: DebitNoteCreate(**values); assert False
        except ValueError: pass
def test_response_contract_separates_states_and_exposes_artifacts(tmp_path,monkeypatch):
    monkeypatch.setattr(service,"ROOT",tmp_path)
    value=FiscalDebitNote(id="n",tenant_id="t",affected_emission_id="e",environment="BETA",issuer_ruc="20123456789",document_type="08",series="F001",number=1,currency="PEN",reason_code="02",reason="AUMENTO",affected_series="F001",affected_number=9,total=Decimal("11.80"),taxable=Decimal("10"),igv=Decimal("1.80"),mechanism="GLOBAL_OR_LINES",catalog_version="10-v1",snapshot_json="{}",payload_hash="a"*64,idempotency_key="k",transport_status="SENDING")
    value.created_at=datetime.now(UTC); service._apply(value,accepted_result()); read=DebitNoteRead.model_validate(value)
    assert read.document_type=="08" and read.affected_document_id=="e" and read.transport_status=="DELIVERED" and read.tax_status=="ACCEPTED"
    assert read.has_xml and read.has_pdf and read.has_cdr
from decimal import Decimal


def test_debit_note_boleta_uses_sunat_type_03_and_b_series():
    from types import SimpleNamespace

    import pytest

    emission = SimpleNamespace(document_type="BOLETA")
    assert service._affected_sunat_type(emission) == "03"
    service._validate_affected_series(emission, "B001")
    with pytest.raises(ValueError):
        service._validate_affected_series(emission, "F001")
