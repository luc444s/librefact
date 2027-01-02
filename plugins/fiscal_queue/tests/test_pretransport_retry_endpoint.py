from __future__ import annotations

import pytest
from fastapi import HTTPException

from plugins.fiscal_queue.backend import router as fiscal_router


def test_pretransport_endpoint_requires_worker_token(monkeypatch):
    monkeypatch.delenv(fiscal_router.WORKER_TOKEN_ENV, raising=False)
    with pytest.raises(HTTPException) as exc:
        fiscal_router.retry_pre_transport_emissions(worker_token="any", db=object())
    assert exc.value.status_code == 503

    monkeypatch.setenv(fiscal_router.WORKER_TOKEN_ENV, "service-secret")
    with pytest.raises(HTTPException) as exc:
        fiscal_router.retry_pre_transport_emissions(worker_token=None, db=object())
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        fiscal_router.retry_pre_transport_emissions(worker_token="wrong", db=object())
    assert exc.value.status_code == 401


def test_pretransport_endpoint_returns_retried_counts(monkeypatch):
    monkeypatch.setenv(fiscal_router.WORKER_TOKEN_ENV, "service-secret")
    calls = []
    monkeypatch.setattr(
        fiscal_router.emissions,
        "retry_pre_transport_batch",
        lambda db: calls.append(db) or {"retried": 3, "failed": 1},
    )
    db = object()

    response = fiscal_router.retry_pre_transport_emissions(
        worker_token="service-secret", db=db
    )

    assert response.retried == 3
    assert response.failed == 1
    assert calls == [db]


def test_pretransport_endpoint_is_registered():
    paths = {(route.path, tuple(sorted(route.methods))) for route in fiscal_router.router.routes}
    assert ("/internal/fiscal-jobs/retry-pre-transport", ("POST",)) in paths
