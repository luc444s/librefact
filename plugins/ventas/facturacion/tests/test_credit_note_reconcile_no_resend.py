import json
from types import SimpleNamespace

import pytest

from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.backend.services import adapter_client
from plugins.ventas.facturacion.tests.credit_note_helpers import note


class _DB:
    def __init__(self):
        self.flushed = False

    def flush(self):
        self.flushed = True


def _unknown_note():
    return note(
        tax_status="UNKNOWN",
        transport_status="UNKNOWN",
        snapshot_json=json.dumps({"issuer": {"ruc": "20123456789"}, "document": {"type": "credit_note"}}),
        response_json=json.dumps({"timeout": True}),
    )


def test_reconcile_calls_status_consultation_and_never_emits(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = _unknown_note()
    calls = {"consult": 0, "emit": 0}

    def consult(payload):
        calls["consult"] += 1
        return {
            "success": True,
            "status": "accepted",
            "cdr_code": "0",
            "cdr_zip_base64": None,
            "cdr_notes": ["4092 - Observacion"],
        }

    def emit(payload):
        calls["emit"] += 1
        raise AssertionError("reconciliation must never re-emit")

    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)
    monkeypatch.setattr(adapter_client, "reconcile_document", consult)
    monkeypatch.setattr(adapter_client, "emit_document", emit)
    db = _DB()

    service.reconcile(db, "tenant", "note-id")

    assert calls == {"consult": 1, "emit": 0}
    # Accepted evidence without XML must stay repairable, never ACCEPTED.
    assert value.tax_status == "UNKNOWN"
    assert "artifact_error" in json.loads(value.response_json)
    assert db.flushed


def test_reconcile_source_has_no_emit_fallback():
    source = __import__("inspect").getsource(service.reconcile)
    assert "reconcile_document" in source
    assert "emit_document" not in source


def test_reconcile_only_allows_unknown_notes(monkeypatch):
    value = note(tax_status="ACCEPTED")
    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)
    with pytest.raises(ValueError):
        service.reconcile(_DB(), "tenant", "note-id")


def test_reconcile_preserves_recorded_sunat_hash_for_later_repair(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note(
        tax_status="UNKNOWN",
        transport_status="UNKNOWN",
        snapshot_json=json.dumps({"issuer": {"ruc": "20123456789"}}),
        response_json=json.dumps({
            "success": True,
            "status": "accepted",
            "cdr_code": "0",
            "xml_signed_hash": "b" * 64,
        }),
    )
    monkeypatch.setattr(service, "get", lambda db, tenant_id, note_id: value)
    monkeypatch.setattr(adapter_client, "reconcile_document", lambda payload: {
        "success": True,
        "status": "accepted",
        "cdr_code": "0",
        "cdr_zip_base64": None,
        "cdr_notes": [],
    })
    db = _DB()

    service.reconcile(db, "tenant", "note-id")

    stored = json.loads(value.response_json)
    assert stored["xml_signed_hash"] == "b" * 64
    assert value.tax_status == "UNKNOWN"  # XML still missing, but repairable
