from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from systutor.api.deps import get_db_session

from plugins.gre.backend.errors import GrePreflightNotReady
from plugins.nubefact_compat.backend import router
from plugins.nubefact_compat.backend.models import (
    NubefactExternalIdentity,
    NubefactIntegration,
)
from plugins.nubefact_compat.backend.services import auth, orchestrator, series
from plugins.nubefact_compat.backend.services.order_bridge import response_base

FIXTURES = Path(__file__).parent / "fixtures" / "legacy"


def _schema(engine):
    statements = (
        "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))",
        "CREATE TABLE nubefact_integrations (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) UNIQUE NOT NULL, issuer_ruc VARCHAR(11) NOT NULL, environment VARCHAR(16) NOT NULL, enabled BOOLEAN NOT NULL, rate_limit_per_minute INTEGER NOT NULL, compat_mode VARCHAR(24) NOT NULL, created_at DATETIME)",
        "CREATE TABLE nubefact_tokens (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, selector VARCHAR(16) NOT NULL, token_hash VARCHAR(64) NOT NULL, label VARCHAR(100), revoked_at DATETIME, last_used_at DATETIME, created_at DATETIME, UNIQUE(integration_id, selector))",
        "CREATE TABLE nubefact_rate_windows (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, window_start DATETIME NOT NULL, request_count INTEGER NOT NULL, UNIQUE(integration_id, window_start))",
        "CREATE TABLE nubefact_audit (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, token_id VARCHAR(36), action VARCHAR(40) NOT NULL, outcome VARCHAR(16) NOT NULL, detail_json TEXT NOT NULL, created_at DATETIME)",
        "CREATE TABLE nubefact_series_aliases (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, document_type VARCHAR(24) NOT NULL, legacy_series VARCHAR(255) NOT NULL, canonical_series VARCHAR(4) NOT NULL, is_default BOOLEAN NOT NULL, created_at DATETIME, UNIQUE(integration_id, document_type, legacy_series))",
        "CREATE TABLE nubefact_external_identities (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, environment VARCHAR(16) NOT NULL, document_type VARCHAR(8) NOT NULL, external_series VARCHAR(255) NOT NULL, external_number INTEGER NOT NULL, canonical_series VARCHAR(4) NOT NULL, canonical_number INTEGER NOT NULL, payload_hash VARCHAR(64) NOT NULL, response_json TEXT NOT NULL, created_at DATETIME, UNIQUE(integration_id, environment, document_type, external_series, external_number))",
    )
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


@pytest.fixture()
def legacy_api(monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "sqlite-test-pepper")
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    _schema(engine)
    factory = sessionmaker(engine, class_=Session, expire_on_commit=False)
    credentials = []
    with factory() as db:
        for index in range(2):
            tenant_id = f"tenant-{index}"
            db.execute(text("INSERT INTO tenants(id, slug) VALUES (:id, :slug)"), {"id": tenant_id, "slug": tenant_id})
            integration = NubefactIntegration(tenant_id=tenant_id, issuer_ruc="20123456789", environment="BETA", compat_mode="legacy_permissive", rate_limit_per_minute=100)
            db.add(integration); db.flush()
            _, token = auth.issue(db, integration, label="sqlite-test")
            credentials.append((integration.id, token))
        db.commit()
    monkeypatch.setattr(series, "resolve", lambda db, integration, **kwargs: "B001")
    app = FastAPI(); app.include_router(router.public_router)
    def dependency():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db_session] = dependency
    yield TestClient(app), factory, credentials
    engine.dispose()


def _payload(name="long-series-iso"):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _post(client, credential, payload):
    integration, token = credential
    return client.post(f"/api/v1/{integration}", headers={"Authorization": f'Token token="{token}"'}, json=payload)


def test_corpus_dry_run_uses_real_token_and_creates_no_fiscal_identity(legacy_api, monkeypatch):
    client, factory, credentials = legacy_api
    monkeypatch.setattr(orchestrator, "_execute_core", lambda *args: pytest.fail("dry_run opened fiscal emission"))
    for path in sorted(FIXTURES.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8")); payload["dry_run"] = True
        response = _post(client, credentials[0], payload)
        assert response.status_code == 200, (path.name, response.text)
        assert response.json()["dry_run"] is True
        assert response.json()["serie"] == "B001"
        assert response.json()["serie_externa"] == payload["serie"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(NubefactExternalIdentity)) == 0


def test_simulated_emission_replay_conflict_and_tenant_isolation(legacy_api, monkeypatch):
    client, factory, credentials = legacy_api
    calls = []
    def simulated(db, integration, data):
        calls.append(integration.tenant_id)
        result = response_base(data, status="ACCEPTED")
        result["simulated"] = True
        return result
    monkeypatch.setattr(orchestrator, "_execute_core", simulated)
    monkeypatch.setattr(orchestrator, "_ensure_canonical_available", lambda *args: None)
    payload = _payload()
    first = _post(client, credentials[0], payload)
    replay = _post(client, credentials[0], payload)
    conflict = _post(client, credentials[0], {**payload, "cliente_denominacion": "OTRO CLIENTE"})
    other_tenant = _post(client, credentials[1], payload)
    assert first.status_code == replay.status_code == other_tenant.status_code == 200
    assert replay.json() == first.json()
    assert first.json()["aceptada_por_sunat"] is True and first.json()["simulated"] is True
    assert conflict.status_code == 409 and "otro contenido" in conflict.json()["errors"]
    assert calls == ["tenant-0", "tenant-1"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(NubefactExternalIdentity)) == 2


def test_gre_preflight_error_is_returned_as_nubefact_error(legacy_api, monkeypatch):
    client, _, credentials = legacy_api

    def fail(*args, **kwargs):
        raise GrePreflightNotReady(
            "El preflight GRE no está listo para emitir.",
            code="GRE_CREDENTIALS_NOT_FOUND",
        )

    monkeypatch.setattr(orchestrator, "_execute_core", fail)
    monkeypatch.setattr(orchestrator, "_ensure_canonical_available", lambda *args: None)
    response = _post(client, credentials[0], _payload())
    assert response.status_code == 422
    assert "preflight GRE" in response.json()["errors"]


def test_gre_failure_message_points_to_credentials_configuration():
    exception = GrePreflightNotReady(
        "El preflight GRE no está listo para emitir.",
        code="GRE_CREDENTIALS_NOT_FOUND",
    )
    message = str(orchestrator._gre_failure(exception, "BETA"))
    assert "credenciales GRE" in message
    assert "BETA" in message
    assert "GRE_CREDENTIALS_NOT_FOUND" in message
