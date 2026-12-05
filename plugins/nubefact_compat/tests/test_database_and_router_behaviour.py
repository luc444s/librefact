from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from plugins.nubefact_compat.backend import router
from plugins.nubefact_compat.backend.models import NubefactAudit, NubefactIntegration, NubefactRateWindow, NubefactToken
from plugins.nubefact_compat.backend.services import auth, orchestrator
from plugins.nubefact_compat.backend.services.contract import normalize
from plugins.nubefact_compat.tests.test_compatibility_behaviour import GRE, INVOICE
from systutor.api.deps import get_db_session


def test_token_rotation_overlap_revocation_and_no_plaintext(pg_factory, integrations, monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "behaviour-pepper")
    integration = integrations[0]
    with pg_factory() as db:
        old_row, old = auth.issue(db, db.merge(integration), label="old")
        new_row, new = auth.issue(db, db.merge(integration), label="new")
        db.commit()
        assert auth.authenticate(db, integration_uuid=integration.id, authorization=old)[1].id == old_row.id
        assert auth.authenticate(db, integration_uuid=integration.id, authorization=new)[1].id == new_row.id
        old_row.revoked_at = datetime.now(UTC); db.commit()
        with pytest.raises(auth.AuthenticationError): auth.authenticate(db, integration_uuid=integration.id, authorization=old)
        assert auth.authenticate(db, integration_uuid=integration.id, authorization=new)[1].id == new_row.id
        persisted = " ".join(f"{row.selector} {row.token_hash}" for row in db.scalars(select(NubefactToken)))
        assert old not in persisted and new not in persisted


def test_database_rate_limit_boundary_and_independent_tenant_windows(pg_factory, integrations):
    with pg_factory() as db:
        first, second = map(db.merge, integrations)
        router._rate_limit(db, first); router._rate_limit(db, first)
        with pytest.raises(Exception) as exc: router._rate_limit(db, first)
        assert getattr(exc.value, "status_code", None) == 429
        router._rate_limit(db, second)
        db.commit()
        counts = {row.integration_id: row.request_count for row in db.scalars(select(NubefactRateWindow))}
        assert counts == {first.id: 2, second.id: 1}


def test_delete_integration_removes_only_current_tenant_data(pg_factory, integrations, monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "delete-pepper")
    first, second = integrations
    with pg_factory() as db:
        current = db.merge(first)
        other = db.merge(second)
        token, _ = auth.issue(db, current, label="delete-me")
        other_token, _ = auth.issue(db, other, label="keep-me")
        db.add(NubefactRateWindow(integration_id=current.id, window_start=datetime.now(UTC).replace(second=0, microsecond=0), request_count=1))
        db.add(NubefactAudit(integration_id=current.id, token_id=token.id, action="TEST", outcome="OK"))
        db.commit()

        tenant = SimpleNamespace(current_tenant_id=current.tenant_id)
        assert router.delete_integration(db=db, tenant=tenant) is None
        assert db.get(NubefactIntegration, current.id) is None
        assert db.get(NubefactToken, token.id) is None
        assert db.scalar(select(func.count()).select_from(NubefactRateWindow).where(NubefactRateWindow.integration_id == current.id)) == 0
        assert db.scalar(select(func.count()).select_from(NubefactAudit).where(NubefactAudit.integration_id == current.id)) == 0
        assert db.get(NubefactIntegration, other.id) is not None
        assert db.get(NubefactToken, other_token.id) is not None

        assert router.delete_integration(db=db, tenant=tenant) is None


def test_fiscal_identity_is_tenant_and_environment_scoped():
    data = normalize(INVOICE)
    a = orchestrator._identity(SimpleNamespace(tenant_id="a", environment="BETA"), data, kind="COM")
    b = orchestrator._identity(SimpleNamespace(tenant_id="b", environment="BETA"), data, kind="COM")
    c = orchestrator._identity(SimpleNamespace(tenant_id="a", environment="PRODUCTION"), data, kind="COM")
    assert len({a, b, c}) == 3


@pytest.mark.parametrize("kind,expected", [(7, "09"), (8, "31")])
def test_gre_types_delegate_persist_domain_ticket_and_pending(kind, expected, monkeypatch):
    raw = {**GRE, "tipo_de_comprobante": kind, "serie": "TTT1" if kind == 7 else "VVV1"}
    if kind == 8:
        raw.update({"destinatario_documento_tipo": 1, "destinatario_documento_numero": "12345678", "destinatario_denominacion": "DESTINO",
            "conductor_documento_tipo": 1, "conductor_documento_numero": "12345678", "conductor_nombre": "JORGE", "conductor_apellidos": "LOPEZ", "conductor_numero_licencia": "Q12345678",
            "sunat_envio_indicador": "03", "entidad_emisora_vehiculo_principal": "06", "tuc_vehiculo_principal": "ABC321981R",
            "pagador_servicio_documento_tipo_identidad": 6, "pagador_servicio_documento_numero_identidad": "20123456789", "pagador_servicio_denominacion": "PAGADOR",
            "items": [{**GRE["items"][0], "partida_arancelaria": "1234567890"}]})
    data = normalize(raw)
    from plugins.gre.backend.services import documents
    captured = {}
    document = SimpleNamespace(id="gre-id", number=1, ticket="gre-ticket", transport_status="DELIVERED", tax_status="PENDING", cdr_code=None)
    monkeypatch.setattr(documents, "create_document", lambda db, **kw: captured.update(kw) or document)
    monkeypatch.setattr(documents, "emit_document", lambda *a, **k: document)
    response = orchestrator._gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant", issuer_ruc="20123456789", environment="BETA"), data)
    assert captured["request"]["document_type"] == expected
    if kind == 8:
        assert captured["request"]["vehicle"]["authority"] == "06"
        assert captured["request"]["items"][0]["normalized_good"] is True
    assert captured["idempotency_key"] == f"nubefact:gre:{kind}:{data['serie']}:1"
    assert response["sunat_ticket_numero"] == "gre-ticket"
    assert response["aceptada_por_sunat"] is False and response["sunat_responsecode"] is None


def test_public_router_contract_auth_replay_conflict_and_errors(pg_factory, integrations, monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "router-pepper")
    integration = integrations[0]
    with pg_factory() as db:
        persisted = db.merge(integration); persisted.rate_limit_per_minute = 10
        _, token = auth.issue(db, persisted); db.commit()
    stored = {"sunat_responsecode": "0", "aceptada_por_sunat": True}
    calls = []
    def execute(db, current, data):
        calls.append(data["cliente_denominacion"])
        if data["cliente_denominacion"] == "OTRO":
            raise orchestrator.CompatibilityConflict("La identidad fiscal ya existe con otro contenido")
        return stored
    monkeypatch.setattr(orchestrator, "execute", execute)
    app = FastAPI(); app.include_router(router.public_router)
    def dependency():
        with pg_factory() as db: yield db
    app.dependency_overrides[get_db_session] = dependency
    client = TestClient(app); url = f"/api/v1/{integration.id}"; headers = {"Authorization": f'Token token="{token}"'}
    assert client.post(url, json=INVOICE).status_code == 401
    first = client.post(url, headers=headers, json=INVOICE); assert first.status_code == 200 and first.json()["sunat_responsecode"] == "0"
    replay = client.post(url, headers=headers, json=INVOICE); assert replay.status_code == 200 and replay.json() == first.json()
    conflict = client.post(url, headers=headers, json={**INVOICE, "cliente_denominacion": "OTRO"})
    assert conflict.status_code == 409 and "errors" in conflict.json()
    assert calls == ["CLIENTE", "CLIENTE", "OTRO"]
