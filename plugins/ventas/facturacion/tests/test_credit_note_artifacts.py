import base64
import json

from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.tests.credit_note_helpers import accepted_result, note


def test_accepted_result_persists_xml_cdr_and_pdf_with_hashes(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note()

    service._apply_result(value, accepted_result())

    assert value.transport_status == "DELIVERED"
    assert value.tax_status == "ACCEPTED"
    assert value.cdr_code == "0"
    assert value.xml_path and value.xml_hash
    assert value.cdr_path and value.cdr_hash
    assert value.pdf_path and value.pdf_hash
    assert (tmp_path / value.xml_path).read_bytes() == b"<signed-credit-note/>"
    assert (tmp_path / value.cdr_path).read_bytes().startswith(b"PK")
    assert (tmp_path / value.pdf_path).read_bytes().startswith(b"%PDF")


def test_accepted_with_cdr_notes_is_accepted_with_observations(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note()

    service._apply_result(value, accepted_result(notes=["4092 - Observacion"]))

    assert value.transport_status == "DELIVERED"
    assert value.tax_status == "ACCEPTED_WITH_OBSERVATIONS"


def test_accepted_without_xml_stays_unknown_and_records_artifact_error(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    result = accepted_result()
    result.pop("xml_base64")
    value = note()

    service._apply_result(value, result)

    # SUNAT accepted (transport delivered) but the fiscal artifact is missing;
    # transport and tax states must remain separate.
    assert value.transport_status == "DELIVERED"
    assert value.tax_status == "UNKNOWN"
    stored = json.loads(value.response_json)
    assert "xml_base64" in stored["artifact_error"]
    assert value.xml_path is None
    assert value.pdf_path  # printable representation still exists


def test_accepted_without_cdr_stays_unknown_instead_of_faking_acceptance(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    result = accepted_result()
    result.pop("cdr_zip_base64")
    value = note()

    service._apply_result(value, result)

    assert value.tax_status == "UNKNOWN"
    assert value.xml_path is not None
    assert "cdr_zip_base64" in json.loads(value.response_json)["artifact_error"]


def test_rejected_result_keeps_xml_but_marks_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    result = accepted_result()
    result.update({"success": False, "status": "rejected", "cdr_code": None, "sunat_code": "1033"})
    value = note()

    service._apply_result(value, result)

    # A fiscal rejection is a CDR outcome, not a transport failure.
    assert value.transport_status == "DELIVERED"
    assert value.tax_status == "REJECTED"
    assert base64.b64decode(result["xml_base64"]) == (tmp_path / value.xml_path).read_bytes()
