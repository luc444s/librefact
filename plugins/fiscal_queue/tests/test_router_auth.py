from __future__ import annotations

import pytest
from fastapi import HTTPException

from plugins.fiscal_queue.backend import router as fiscal_router


def test_worker_token_fails_closed_when_not_configured(monkeypatch):
    monkeypatch.delenv(fiscal_router.WORKER_TOKEN_ENV, raising=False)
    with pytest.raises(HTTPException) as exc:
        fiscal_router._require_worker_token("any-token")
    assert exc.value.status_code == 503


def test_worker_token_rejects_missing_and_wrong_values(monkeypatch):
    monkeypatch.setenv(fiscal_router.WORKER_TOKEN_ENV, "service-secret")
    with pytest.raises(HTTPException) as missing:
        fiscal_router._require_worker_token(None)
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException) as wrong:
        fiscal_router._require_worker_token("wrong")
    assert wrong.value.status_code == 401
    fiscal_router._require_worker_token("service-secret")
