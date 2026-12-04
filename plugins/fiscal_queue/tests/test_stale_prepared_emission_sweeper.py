from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from plugins.fiscal_queue.backend.services import queue, sweeper
from plugins.ventas.facturacion.backend.services import adapter_client


class FakeSession:
    def __init__(self, emissions):
        self.emissions = emissions
        self.flushes = 0

    def scalars(self, _statement):
        return [item for item in self.emissions if item.status == "SENDING"]

    def flush(self):
        self.flushes += 1


def emission(*, saved_at, path="storage/sunat/xml/a.xml", digest="a" * 64):
    return SimpleNamespace(
        id="emission-1", tenant_id="tenant-1", environment="BETA",
        document_type="FACTURA", document_series="F001", document_number=1,
        request_payload='{"issuer":{"ruc":"20123456789"}}', status="SENDING",
        xml_path=path, xml_signed_hash=digest, xml_saved_at=saved_at,
    )


def test_stale_prepared_becomes_unknown_and_enqueues_once_without_transport(monkeypatch):
    now = datetime.now(UTC)
    item = emission(saved_at=now - timedelta(minutes=10))
    db = FakeSession([item])
    jobs = []
    monkeypatch.setenv(sweeper.STALE_PREPARED_SECONDS_ENV, "60")
    monkeypatch.setattr(queue, "enqueue_emission_reconciliation", lambda _db, value: jobs.append(value.id))
    monkeypatch.setattr(adapter_client, "emit_document", lambda *_args: pytest.fail("sweeper must not emit"))
    monkeypatch.setattr(adapter_client, "send_signed_document", lambda *_args: pytest.fail("sweeper must not send"))

    assert sweeper.recover_stale_prepared_emissions(db, now=now) == 1
    assert item.status == "UNKNOWN"
    assert jobs == [item.id]
    assert sweeper.recover_stale_prepared_emissions(db, now=now) == 0
    assert jobs == [item.id]


def test_fresh_or_invalid_prepared_emissions_are_not_recovered(monkeypatch):
    now = datetime.now(UTC)
    values = [
        emission(saved_at=now - timedelta(seconds=10)),
        emission(saved_at=now - timedelta(minutes=10), path=""),
        emission(saved_at=now - timedelta(minutes=10), digest="not-a-sha256"),
        emission(saved_at=None),
    ]
    db = FakeSession(values)
    monkeypatch.setenv(sweeper.STALE_PREPARED_SECONDS_ENV, "60")
    monkeypatch.setattr(queue, "enqueue_emission_reconciliation", lambda *_args: pytest.fail("invalid/fresh artifact enqueued"))
    assert sweeper.recover_stale_prepared_emissions(db, now=now) == 0
    assert all(item.status == "SENDING" for item in values)


def test_enqueue_missing_jobs_runs_stale_recovery_first(monkeypatch):
    calls = []

    def fake_recover(db, *, limit):
        calls.append(("recover", limit))
        return 3

    def fake_gre(db, *, limit):
        calls.append(("gre", limit))
        return 0

    monkeypatch.setattr(sweeper, "recover_stale_prepared_emissions", fake_recover)
    monkeypatch.setattr(sweeper, "enqueue_pending_gre_jobs", fake_gre)
    db = FakeSession([])

    assert sweeper.enqueue_missing_jobs(db, limit=5) == 3
    assert calls[0] == ("recover", 5)
    assert calls[1] == ("gre", 2)
