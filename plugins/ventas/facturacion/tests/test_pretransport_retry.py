from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import emissions

FILE_NOT_FOUND_MESSAGE = (
    "[Errno 2] No such file or directory: '/app/services/greenter-adapter'"
)
PREFIX_MESSAGE = (
    "No se pudo contactar al adaptador fiscal en http://adapter/emit: timeout"
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    FiscalEmission.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


_counter = 0


def _emission(db, **overrides):
    global _counter
    _counter += 1
    now = datetime(2026, 1, 1, tzinfo=UTC)
    values = {
        "id": f"emission-{_counter}",
        "tenant_id": "tenant-1",
        "order_id": f"order-{_counter}",
        "document_type": "BOLETA",
        "document_series": "B001",
        "document_number": _counter,
        "status": "ERROR",
        "environment": "BETA",
        "attempt_count": 1,
        "sunat_error_message": FILE_NOT_FOUND_MESSAGE,
        "request_payload": '{"document": {"type": "boleta"}}',
        "created_at": now,
        "updated_at": now,
    }
    values.update(overrides)
    emission = FiscalEmission(**values)
    db.add(emission)
    db.flush()
    return emission


def test_selects_only_pre_transport_errors_without_cdr_or_prior_attempts(db, monkeypatch):
    eligible_marker = _emission(db, document_number=1)
    eligible_prefix = _emission(
        db, document_type="FACTURA", document_series="F001", sunat_error_message=PREFIX_MESSAGE
    )
    ineligible = [
        _emission(db, status="UNKNOWN", sunat_error_message=FILE_NOT_FOUND_MESSAGE),
        _emission(db, status="ACCEPTED", sunat_error_message=FILE_NOT_FOUND_MESSAGE),
        _emission(db, status="REJECTED", sunat_error_message=FILE_NOT_FOUND_MESSAGE),
        _emission(db, status="SENDING", sunat_error_message=FILE_NOT_FOUND_MESSAGE),
        _emission(db, attempt_count=2, sunat_error_message=FILE_NOT_FOUND_MESSAGE),
        _emission(db, cdr_zip_path="storage/sunat/cdr/a.zip"),
        _emission(db, cdr_response_code="0"),
        _emission(db, sunat_error_message="[Errno 2] otro archivo: /tmp/foo"),
        _emission(db, sunat_error_message=None),
        _emission(db, document_type="NOTA_CREDITO", sunat_error_message=FILE_NOT_FOUND_MESSAGE),
    ]
    db.commit()
    snapshots = [
        (item.id, item.status, item.attempt_count, item.sunat_error_message)
        for item in ineligible
    ]

    calls = []

    def fake_retry(session, *, tenant_id, emission_id):
        calls.append((session, tenant_id, emission_id))
        return object()

    monkeypatch.setattr(emissions, "retry_emission", fake_retry)
    result = emissions.retry_pre_transport_batch(db)

    assert result == {"retried": 2, "failed": 0}
    assert [call[2] for call in calls] == sorted(
        [eligible_marker.id, eligible_prefix.id]
    )
    assert all(call[1] == "tenant-1" for call in calls)
    assert all(call[0] is db for call in calls)
    assert [
        (item.id, item.status, item.attempt_count, item.sunat_error_message)
        for item in ineligible
    ] == snapshots


def test_batch_limit_env_default_and_max(db, monkeypatch):
    for index in range(3):
        _emission(db, document_number=100 + index)
    db.commit()

    calls = []
    monkeypatch.setattr(
        emissions,
        "retry_emission",
        lambda _db, *, tenant_id, emission_id: calls.append(emission_id),
    )

    monkeypatch.delenv(emissions.PRETRANSPORT_RETRY_BATCH_ENV, raising=False)
    assert emissions.pretransport_retry_batch_size() == 5

    monkeypatch.setenv(emissions.PRETRANSPORT_RETRY_BATCH_ENV, "2")
    assert emissions.pretransport_retry_batch_size() == 2
    assert emissions.retry_pre_transport_batch(db) == {"retried": 2, "failed": 0}
    assert len(calls) == 2

    monkeypatch.setenv(emissions.PRETRANSPORT_RETRY_BATCH_ENV, "100")
    assert emissions.pretransport_retry_batch_size() == 20

    monkeypatch.setenv(emissions.PRETRANSPORT_RETRY_BATCH_ENV, "invalid")
    assert emissions.pretransport_retry_batch_size() == 5


def test_failure_in_one_emission_does_not_stop_the_batch(db, monkeypatch):
    first = _emission(db, document_number=201)
    second = _emission(db, document_number=202)
    third = _emission(db, document_number=203)
    db.commit()

    processed = []

    def flaky_retry(_db, *, tenant_id, emission_id):
        if emission_id == second.id:
            raise ValueError("Ya existe otra emisión en proceso")
        processed.append(emission_id)

    monkeypatch.setattr(emissions, "retry_emission", flaky_retry)
    result = emissions.retry_pre_transport_batch(db)

    assert result == {"retried": 2, "failed": 1}
    assert processed == [first.id, third.id]


def test_no_candidates_returns_zero(db, monkeypatch):
    monkeypatch.setattr(
        emissions,
        "retry_emission",
        lambda *_args, **_kwargs: pytest.fail("no eligible emissions expected"),
    )
    assert emissions.retry_pre_transport_batch(db) == {"retried": 0, "failed": 0}
