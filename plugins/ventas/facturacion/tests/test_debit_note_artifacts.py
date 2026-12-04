import json
from plugins.ventas.facturacion.backend.debit_notes import service
from plugins.ventas.facturacion.tests.debit_note_helpers import accepted_result,note
def test_accepted_requires_and_persists_own_xml_pdf_cdr(tmp_path,monkeypatch):
    monkeypatch.setattr(service,"ROOT",tmp_path); value=note(); service._apply(value,accepted_result())
    assert value.tax_status=="ACCEPTED" and all(getattr(value,f"{x}_hash") for x in ("xml","pdf","cdr"))
    assert "debit-notes/BETA" in value.xml_path and "-08-" in value.xml_path
def test_acceptance_without_cdr_stays_unknown(tmp_path,monkeypatch):
    monkeypatch.setattr(service,"ROOT",tmp_path); result=accepted_result(); result.pop("cdr_zip_base64"); value=note(); service._apply(value,result)
    assert value.tax_status=="UNKNOWN" and value.cdr_path is None
def test_rejection_keeps_transport_and_tax_separate(tmp_path,monkeypatch):
    monkeypatch.setattr(service,"ROOT",tmp_path); result=accepted_result(); result.update(success=False,status="rejected",cdr_code=None,sunat_code="1033"); value=note(); service._apply(value,result)
    assert value.transport_status=="DELIVERED" and value.tax_status=="REJECTED"
