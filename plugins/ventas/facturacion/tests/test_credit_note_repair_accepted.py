import base64
import hashlib
import json

import pytest

from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.backend.services import adapter_client
from plugins.ventas.facturacion.tests.credit_note_helpers import note

XML = b"<CreditNote><signed/></CreditNote>"
XML_HASH = hashlib.sha256(XML).hexdigest()


class _DB:
    def __init__(self):
        self.flushed = False

    def flush(self):
        self.flushed = True


def _accepted_response(notes=None):
    return {
        "success": True,
        "status": "accepted",
        "cdr_code": "0",
        "xml_signed_hash": XML_HASH,
        "cdr_zip_base64": base64.b64encode(b"PK\x03\x04cdr").decode(),
        "cdr_notes": notes or [],
    }


def _repairable_note(**changes):
    return note(
        tax_status="UNKNOWN",
        transport_status="UNKNOWN",
        response_json=json.dumps(_accepted_response(["4092 - Observacion"])),
        snapshot_json=json.dumps({"issuer": {"ruc": "20123456789"}}),
        **changes,
    )


def test_repair_reconstructs_xml_from_snapshot_without_reemitting(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = _repairable_note()
    calls = {"sign": 0, "emit": 0}

    def sign(payload):
        calls["sign"] += 1
        return {
            "success": True,
            "status": "signed",
            "xml_signed_hash": XML_HASH,
            "xml_base64": base64.b64encode(XML).decode(),
        }

    def emit(payload):
        calls["emit"] += 1
        raise AssertionError("repair must never re-emit")

    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)
    monkeypatch.setattr(adapter_client, "sign_document", sign)
    monkeypatch.setattr(adapter_client, "emit_document", emit)
    db = _DB()

    service.repair_artifacts(db, "tenant", "note-id")

    assert calls == {"sign": 1, "emit": 0}
    assert value.xml_hash == XML_HASH
    assert (tmp_path / value.xml_path).read_bytes() == XML
    assert value.cdr_path and value.cdr_hash
    assert value.pdf_path and value.pdf_hash
    assert value.cdr_code == "0"
    assert value.transport_status == "DELIVERED"
    assert value.tax_status == "ACCEPTED_WITH_OBSERVATIONS"
    assert db.flushed


def test_repair_aborts_when_reconstructed_hash_does_not_match_sunat(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = _repairable_note()
    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)
    monkeypatch.setattr(
        adapter_client,
        "sign_document",
        lambda payload: {
            "success": True,
            "status": "signed",
            "xml_signed_hash": "f" * 64,
            "xml_base64": base64.b64encode(b"different").decode(),
        },
    )

    with pytest.raises(ValueError, match="no coincide"):
        service.repair_artifacts(_DB(), "tenant", "note-id")

    assert value.xml_path is None
    assert value.tax_status == "UNKNOWN"


def test_repair_rejects_notes_without_acceptance_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note(response_json=json.dumps({"success": False, "status": "rejected"}), tax_status="REJECTED")
    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)

    with pytest.raises(ValueError, match="aceptación"):
        service.repair_artifacts(_DB(), "tenant", "note-id")


def test_repair_does_not_overwrite_conflicting_existing_xml(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = _repairable_note(xml_path="storage/x.xml", xml_hash="a" * 64)
    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)

    with pytest.raises(ValueError, match="no coincide"):
        service.repair_artifacts(_DB(), "tenant", "note-id")
