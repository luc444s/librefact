import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plugins.ventas.facturacion.backend.services import adapter_client, emissions


class FakeSession:
    def __init__(self, emission):
        self.emission = emission
        self.scalar_calls = 0
        self.flush_calls = 0

    def scalar(self, _statement):
        self.scalar_calls += 1
        return self.emission if self.scalar_calls == 1 else None

    def flush(self):
        self.flush_calls += 1


def _emission(status):
    return SimpleNamespace(
        id="emission-1",
        tenant_id="tenant-1",
        order_id="order-1",
        status=status,
        attempt_count=2,
        last_attempt_at=datetime(2026, 1, 1, tzinfo=UTC),
        request_payload=json.dumps({"document": {"type": "factura"}}),
        sunat_error_message=None,
    )


def test_unknown_retry_is_rejected_without_mutation_or_adapter_call(monkeypatch):
    emission = _emission("UNKNOWN")
    original = (emission.status, emission.attempt_count, emission.last_attempt_at)
    db = FakeSession(emission)
    monkeypatch.setattr(
        adapter_client,
        "emit_document",
        lambda _payload: pytest.fail("UNKNOWN must never reach the adapter"),
    )

    with pytest.raises(ValueError, match="UNKNOWN"):
        emissions.retry_emission(db, tenant_id="tenant-1", emission_id=emission.id)

    assert (emission.status, emission.attempt_count, emission.last_attempt_at) == original
    assert db.flush_calls == 0


def test_rejected_retry_reaches_adapter_once(monkeypatch):
    emission = _emission("REJECTED")
    db = FakeSession(emission)
    calls = []

    def emit(payload):
        calls.append(payload)
        return {"success": True, "status": "accepted"}

    monkeypatch.setattr(adapter_client, "emit_document", emit)

    result = emissions.retry_emission(db, tenant_id="tenant-1", emission_id=emission.id)

    assert result.status == "ACCEPTED"
    assert result.attempt_count == 3
    assert len(calls) == 1


def test_successful_resend_clears_previous_error(monkeypatch):
    emission = _emission("REJECTED")
    emission.sunat_error_code = "0110"
    emission.sunat_error_message = "No se pudo obtener la informacion del tipo de usuario"
    db = FakeSession(emission)
    monkeypatch.setattr(
        adapter_client,
        "emit_document",
        lambda _payload: {"success": True, "status": "accepted"},
    )

    result = emissions.retry_emission(db, tenant_id="tenant-1", emission_id=emission.id)

    assert result.status == "ACCEPTED"
    assert result.sunat_error_code is None
    assert result.sunat_error_message is None


def test_error_retry_still_reaches_adapter_once(monkeypatch):
    emission = _emission("ERROR")
    db = FakeSession(emission)
    calls = []

    def emit(payload):
        calls.append(payload)
        return {"success": True, "status": "accepted"}

    monkeypatch.setattr(adapter_client, "emit_document", emit)

    result = emissions.retry_emission(db, tenant_id="tenant-1", emission_id=emission.id)

    assert result.status == "ACCEPTED"
    assert result.attempt_count == 3
    assert len(calls) == 1


def test_ambiguous_failure_during_error_retry_becomes_unknown(monkeypatch):
    emission = _emission("ERROR")
    db = FakeSession(emission)

    def fail(_payload):
        raise adapter_client.AmbiguousEmissionError("timeout")

    monkeypatch.setattr(adapter_client, "emit_document", fail)
    emissions.retry_emission(db, tenant_id="tenant-1", emission_id=emission.id)

    assert emission.status == "UNKNOWN"
