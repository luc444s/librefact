import base64
import hashlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plugins.ventas.facturacion.backend.services import adapter_client, emissions


def _payload():
    return {"issuer": {"ruc": "20123456789"}, "document": {"type": "invoice", "serie": "F001", "number": 1}}


def _xml():
    return b'''<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">
    <ID>F001-1</ID><InvoiceTypeCode>01</InvoiceTypeCode>
    <AccountingSupplierParty><PartyIdentification><ID>20123456789</ID></PartyIdentification></AccountingSupplierParty>
    </Invoice>'''


def test_signed_xml_is_atomically_persisted_with_hash_before_transport(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    xml = _xml()
    digest = hashlib.sha256(xml).hexdigest()
    emission = SimpleNamespace(xml_filename=None, xml_signed_hash=None, xml_path=None, xml_size=None, xml_saved_at=None)
    result = emissions._persist_signed_xml(emission, _payload(), {
        "xml_base64": base64.b64encode(xml).decode(),
        "xml_signed_hash": digest,
        "xml_filename": "20123456789-01-F001-1",
    })
    assert result == xml
    assert (tmp_path / emission.xml_path).read_bytes() == xml
    assert emission.xml_signed_hash == digest
    assert emission.xml_size == len(xml)


def test_existing_artifact_with_different_bytes_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    xml = _xml()
    digest = hashlib.sha256(xml).hexdigest()
    emission = SimpleNamespace(xml_filename=None, xml_signed_hash=None, xml_path=None, xml_size=None, xml_saved_at=None)
    signed = {"xml_base64": base64.b64encode(xml).decode(), "xml_signed_hash": digest, "xml_filename": "20123456789-01-F001-1"}
    emissions._persist_signed_xml(emission, _payload(), signed)
    (tmp_path / emission.xml_path).write_bytes(b"different")
    with pytest.raises(ValueError, match="bytes diferentes"):
        emissions._persist_signed_xml(emission, _payload(), signed)


class _CommittedSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _emission():
    return SimpleNamespace(
        status="SENDING", xml_filename=None, xml_signed_hash=None, xml_path=None,
        xml_size=None, xml_saved_at=None,
    )


def test_crash_window_has_committed_recoverable_xml_before_send(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    xml = _xml()
    monkeypatch.setattr(adapter_client, "sign_document", lambda _payload: {
        "xml_base64": base64.b64encode(xml).decode(),
        "xml_signed_hash": hashlib.sha256(xml).hexdigest(),
        "xml_filename": "20123456789-01-F001-1",
    })
    monkeypatch.setattr(adapter_client, "send_signed_document", lambda *_args: pytest.fail("transport opened during prepare"))
    db = _CommittedSession()
    emission = _emission()
    prepared = emissions._prepare_and_commit(db, emission, _payload())
    assert db.commits == 1
    assert prepared == (tmp_path / emission.xml_path).read_bytes()
    assert emission.status == "SENDING"  # retry_emission rejects this state


def test_timeout_occurs_only_after_committed_artifact_and_is_ambiguous(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    xml = _xml()
    monkeypatch.setattr(adapter_client, "sign_document", lambda _payload: {
        "xml_base64": base64.b64encode(xml).decode(),
        "xml_signed_hash": hashlib.sha256(xml).hexdigest(),
        "xml_filename": "20123456789-01-F001-1",
    })
    db = _CommittedSession()
    emission = _emission()
    prepared = emissions._prepare_and_commit(db, emission, _payload())
    monkeypatch.setattr(adapter_client, "send_signed_document", lambda *_args: (_ for _ in ()).throw(adapter_client.AmbiguousEmissionError("timeout")))
    with pytest.raises(adapter_client.AmbiguousEmissionError):
        emissions._send_prepared(emission, _payload(), prepared)
    assert db.commits == 1
    assert hashlib.sha256((tmp_path / emission.xml_path).read_bytes()).hexdigest() == emission.xml_signed_hash


def test_retry_timeout_becomes_unknown_with_artifact_and_cannot_resend(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    xml = _xml()
    emission = SimpleNamespace(
        id="emission-1", tenant_id="tenant-1", order_id="order-1", status="ERROR",
        attempt_count=1, last_attempt_at=datetime.now(UTC), request_payload=json.dumps(_payload()),
        sunat_error_message=None, xml_filename=None, xml_signed_hash=None, xml_path=None,
        xml_size=None, xml_saved_at=None, document_type="FACTURA", document_series="F001",
        document_number=1, environment="BETA",
    )

    class Session(_CommittedSession):
        def __init__(self):
            super().__init__()
            self.scalar_calls = 0

        def scalar(self, _statement):
            self.scalar_calls += 1
            return emission if self.scalar_calls == 1 else None

        def flush(self):
            pass

    db = Session()
    monkeypatch.setattr(adapter_client, "sign_document", lambda _payload: {
        "xml_base64": base64.b64encode(xml).decode(), "xml_signed_hash": hashlib.sha256(xml).hexdigest(),
        "xml_filename": "20123456789-01-F001-1",
    })
    monkeypatch.setattr(adapter_client, "send_signed_document", lambda *_args: (_ for _ in ()).throw(adapter_client.AmbiguousEmissionError("timeout")))
    monkeypatch.setattr(emissions, "_enqueue_if_unknown", lambda *_args: None)
    result = emissions.retry_emission(db, tenant_id="tenant-1", emission_id="emission-1")
    assert result.status == "UNKNOWN"
    assert db.commits == 2  # prepared metadata, then UNKNOWN outcome
    assert hashlib.sha256((tmp_path / result.xml_path).read_bytes()).hexdigest() == result.xml_signed_hash
    db.scalar_calls = 0
    with pytest.raises(ValueError, match="UNKNOWN"):
        emissions.retry_emission(db, tenant_id="tenant-1", emission_id="emission-1")
