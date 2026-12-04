from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from plugins.nubefact_compat.backend import router
from plugins.nubefact_compat.backend.models import NubefactRateWindow, NubefactRequest, NubefactToken
from plugins.nubefact_compat.backend.services import auth, orchestrator
from plugins.nubefact_compat.backend.services.contract import normalize
from plugins.nubefact_compat.tests.test_compatibility_behaviour import ANNUL, CONSULT_ANNUL, GRE, INVOICE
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


def test_same_fiscal_identity_is_tenant_isolated_for_replay_and_conflict(pg_factory, integrations):
    invoice = normalize(INVOICE)
    with pg_factory() as db:
        a, b = map(db.merge, integrations)
        ra, created_a = orchestrator._reserve(db, a, invoice); db.commit()
        rb, created_b = orchestrator._reserve(db, b, invoice); db.commit()
        assert created_a and created_b and ra.id != rb.id
        assert orchestrator._reserve(db, a, invoice)[0].id == ra.id
        with pytest.raises(orchestrator.CompatibilityConflict):
            orchestrator._reserve(db, a, {**invoice, "items": [{**invoice["items"][0], "total": "119"}]})
        assert orchestrator._reserve(db, b, invoice)[0].id == rb.id


@pytest.mark.parametrize("sunat_type,series,communication", [("01", "FFF1", "RA"), ("03", "BBB1", "RC")])
def test_ra_rc_generation_and_consultation_delegate_and_persist(sunat_type, series, communication, monkeypatch):
    record = SimpleNamespace(id="request", sunat_type=sunat_type, series=series, number=1, tax_status="ACCEPTED", adapter_payload_json="{}", payload_json=json.dumps(INVOICE), operation=None, domain_kind=None, domain_id=None, response_json=None)
    item = SimpleNamespace(id="annul-id", tax_status="PENDING", ticket="ticket-ra", cdr_description=None, cdr_code=None, cdr_zip_base64=None)
    calls = []
    from plugins.fiscal_annulments.backend.services import annulments
    monkeypatch.setattr(annulments, "create_external", lambda db, **kw: calls.append(("create", kw)) or item)
    monkeypatch.setattr(annulments, "transmit", lambda db, value: calls.append(("transmit", value.id)) or value)
    response = orchestrator._annul(SimpleNamespace(), SimpleNamespace(tenant_id="tenant", issuer_ruc="20123456789", environment="BETA"), record, ANNUL)
    assert calls[0][1]["document_type"] == sunat_type
    assert ("RC" if calls[0][1]["document_type"] == "03" else "RA") == communication
    assert record.domain_id == "annul-id" and record.domain_kind == "FISCAL_ANNULMENT"
    assert response["sunat_ticket_numero"] == "ticket-ra" and response["aceptada_por_sunat"] is False
    monkeypatch.setattr(annulments, "get", lambda *a, **k: item)
    monkeypatch.setattr(annulments, "reconcile", lambda *a, **k: calls.append(("reconcile", k["annulment_id"])) or item)
    consulted = orchestrator._consult_annulment(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), record, CONSULT_ANNUL)
    assert consulted["sunat_responsecode"] is None and calls[-1] == ("reconcile", "annul-id")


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
    record = SimpleNamespace(id="request", response_json=None, domain_id=None, transport_status=None, tax_status=None)
    monkeypatch.setattr(orchestrator, "_reserve", lambda *a: (record, True))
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
    assert record.domain_id == "gre-id" and response["sunat_ticket_numero"] == "gre-ticket"
    assert response["aceptada_por_sunat"] is False and response["sunat_responsecode"] is None


def test_postgres_same_identity_exactly_once_transport_and_conflict(pg_factory, integrations, monkeypatch):
    invoice = normalize(INVOICE)
    integration = integrations[0]; barrier = threading.Barrier(2); calls = []; results = []; errors = []
    monkeypatch.setattr(orchestrator.adapter_client, "emit", lambda payload: calls.append(payload) or {"success": True, "cdr_code": "0", "cdr_description": "OK"})
    def run(payload):
        try:
            with pg_factory() as db:
                barrier.wait(timeout=10); results.append(orchestrator._emit(db, db.merge(integration), payload)); db.commit()
        except Exception as exc: errors.append(exc)
    threads = [threading.Thread(target=run, args=(invoice,)) for _ in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join(20); assert not thread.is_alive()
    assert not errors and len(results) == 2 and len(calls) == 1
    with pg_factory() as db:
        assert db.scalar(select(func.count()).select_from(NubefactRequest)) == 1
        with pytest.raises(orchestrator.CompatibilityConflict): orchestrator._emit(db, db.merge(integration), {**invoice, "cliente_denominacion": "OTRO"})
    assert len(calls) == 1


def test_public_router_contract_auth_replay_conflict_and_errors(pg_factory, integrations, monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "router-pepper")
    integration = integrations[0]
    with pg_factory() as db:
        persisted = db.merge(integration); persisted.rate_limit_per_minute = 10
        _, token = auth.issue(db, persisted); db.commit()
    monkeypatch.setattr(orchestrator.adapter_client, "emit", lambda p: {"success": True, "cdr_code": "0", "cdr_description": "OK"})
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
