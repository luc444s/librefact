import base64
import importlib
import json
from types import SimpleNamespace

import pytest

from plugins.nubefact_compat.backend.services import auth, orchestrator
from plugins.nubefact_compat.backend.services.contract import digest, normalize


# Payload values are the documented JSON-manual forms (including numeric
# strings and DD-MM-YYYY), deliberately not pre-normalized Python values.
INVOICE = {"operacion": "generar_comprobante", "tipo_de_comprobante": "1", "serie": "FFF1", "numero": "1", "fecha_de_emision": "04-11-2026", "cliente_tipo_de_documento": "6", "cliente_numero_de_documento": "20100070970", "cliente_denominacion": "CLIENTE", "items": [{"unidad_de_medida": "NIU", "descripcion": "PRODUCTO", "cantidad": "1", "valor_unitario": "100", "igv": "18", "total": "118"}]}
CONSULT = {"operacion": "consultar_comprobante", "tipo_de_comprobante": "1", "serie": "FFF1", "numero": "1"}
ANNUL = {"operacion": "generar_anulacion", "tipo_de_comprobante": "1", "serie": "FFF1", "numero": "1", "motivo": "ERROR"}
CONSULT_ANNUL = {"operacion": "consultar_anulacion", "tipo_de_comprobante": "1", "serie": "FFF1", "numero": "1"}
CONSULT_GRE = {"operacion": "consultar_guia", "tipo_de_comprobante": "7", "serie": "TTT1", "numero": "1"}
GRE = {"operacion": "generar_guia", "tipo_de_comprobante": "7", "serie": "TTT1", "numero": "1", "fecha_de_emision": "01-12-2026", "fecha_de_inicio_de_traslado": "02-12-2026", "fecha_de_entrega_al_transportista": "02-12-2026", "cliente_tipo_de_documento": "6", "cliente_numero_de_documento": "20600695771", "cliente_denominacion": "DESTINO", "peso_bruto_total": "1", "peso_bruto_unidad_de_medida": "KGM", "motivo_de_traslado": "01", "numero_de_bultos": "1", "tipo_de_transporte": "01", "transportista_documento_tipo": "6", "transportista_documento_numero": "20600695771", "transportista_denominacion": "TRANSPORTES", "transportista_placa_numero": "ABC444", "punto_de_partida_ubigeo": "150101", "punto_de_partida_direccion": "PARTIDA", "punto_de_llegada_ubigeo": "150102", "punto_de_llegada_direccion": "LLEGADA", "items": [{"unidad_de_medida": "NIU", "descripcion": "BIEN", "cantidad": "1"}]}


@pytest.mark.parametrize("fixture", [INVOICE, CONSULT, ANNUL, CONSULT_ANNUL, GRE, CONSULT_GRE])
def test_each_documented_operation_fixture_is_accepted(fixture):
    value = normalize(fixture)
    assert value["operacion"] == fixture["operacion"]
    assert isinstance(value["numero"], int)


def test_token_hash_uses_pepper_and_plaintext_is_not_stored(monkeypatch):
    monkeypatch.setenv("NUBEFACT_TOKEN_PEPPER", "test-pepper")
    assert auth._hash("selector.secret") != auth._hash("selector.other")
    assert "selector.secret" not in auth._hash("selector.secret")
    assert auth.parse_authorization('Token token="selector.secret"') == "selector.secret"


def test_same_identity_replays_but_different_content_conflicts(monkeypatch):
    record = SimpleNamespace(payload_hash=digest(INVOICE), response_json=json.dumps({"state": "saved"}))
    monkeypatch.setattr(orchestrator, "_query", lambda *a, **k: record)
    assert orchestrator._reserve(None, SimpleNamespace(), INVOICE) == (record, False)
    with pytest.raises(orchestrator.CompatibilityConflict):
        orchestrator._reserve(None, SimpleNamespace(), {**INVOICE, "total": 999})


def test_pretransport_and_ambiguous_failures_have_distinct_safe_states(monkeypatch):
    record = SimpleNamespace(adapter_payload_json=None, transport_status=None, tax_status=None, response_json=None)
    monkeypatch.setattr(orchestrator, "_reserve", lambda *a: (record, True))
    monkeypatch.setattr(orchestrator.mapper, "to_adapter", lambda *a: {})
    monkeypatch.setattr(orchestrator.adapter_client, "emit", lambda p: (_ for _ in ()).throw(orchestrator.adapter_client.PreTransportError("no socket")))
    assert orchestrator._emit(SimpleNamespace(flush=lambda: None), SimpleNamespace(issuer_ruc="1"), INVOICE)["sunat_description"] == "No se abrió transporte hacia SUNAT"
    assert record.tax_status == "PENDING"


def test_unknown_recovery_only_consults_and_preserves_unknown_on_failure(monkeypatch):
    old = orchestrator._base(INVOICE, status="UNKNOWN")
    record = SimpleNamespace(tax_status="UNKNOWN", adapter_payload_json="{}", response_json=json.dumps(old))
    calls = []
    monkeypatch.setattr(orchestrator.adapter_client, "status", lambda p: calls.append("status") or (_ for _ in ()).throw(orchestrator.adapter_client.AmbiguousTransportError("timeout")))
    assert orchestrator._consult(record, CONSULT)["aceptada_por_sunat"] is False
    assert calls == ["status"]


def test_nubefact_response_shape_preserves_nulls_links_hash_qr_and_zip():
    result = {"success": True, "cdr_code": "0", "cdr_description": "ACEPTADO", "cdr_zip_base64": "Q0RS", "xml_zip_base64": "WE1M", "pdf_zip_base64": "UERG", "hash": "HASH", "qr": "QR", "enlace": "https://example.test/doc"}
    response = orchestrator._response(INVOICE, result, "ACCEPTED")
    assert response["sunat_note"] is None
    assert response["aceptada_por_sunat"] is True
    assert (response["codigo_hash"], response["cadena_para_codigo_qr"]) == ("HASH", "QR")
    assert (response["cdr_zip_base64"], response["xml_zip_base64"], response["pdf_zip_base64"]) == ("Q0RS", "WE1M", "UERG")
    assert response["enlace"].startswith("https://")


def test_gre_annulment_is_explicitly_rejected():
    gre_record = SimpleNamespace(sunat_type="09", tax_status="ACCEPTED")
    with pytest.raises(orchestrator.CompatibilityConflict, match="GRE"):
        orchestrator._annul(None, SimpleNamespace(), gre_record, ANNUL)


def test_consultar_guia_reconciles_with_ticket_and_builds_real_artifacts(monkeypatch):
    from plugins.gre.backend.services import artifacts, documents
    record = SimpleNamespace(domain_kind="GRE", domain_id="gre-id", response_json='{"state": "original"}')
    document = SimpleNamespace(id="gre-id", ticket="gre-ticket", tax_status="PENDING", cdr_code=None, cdr_description=None, cdr_observations_json=None)
    calls = []
    monkeypatch.setattr(documents, "get_document", lambda db, **kw: document)
    def reconcile(db, **kw):
        calls.append(kw["document_id"])
        document.tax_status = "ACCEPTED_WITH_OBSERVATIONS"
        document.cdr_code = "0"
        document.cdr_description = "ACEPTADO CON OBSERVACIONES"
        document.cdr_observations_json = json.dumps({"observations": ["OBS 1", "OBS 2"]})
        return document
    monkeypatch.setattr(documents, "reconcile_document", reconcile)
    monkeypatch.setattr(artifacts, "read", lambda doc, kind: ("f.zip", "application/zip", b"XML") if kind == "zip" else ("R.zip", "application/zip", b"CDR"))
    response = orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), record, normalize(CONSULT_GRE))
    assert calls == ["gre-id"]
    assert response["aceptada_por_sunat"] is True
    assert response["sunat_ticket_numero"] == "gre-ticket"
    assert response["sunat_responsecode"] == "0"
    assert response["sunat_note"] == "OBS 1\nOBS 2"
    assert response["xml_zip_base64"] == base64.b64encode(b"XML").decode()
    assert response["cdr_zip_base64"] == base64.b64encode(b"CDR").decode()
    assert response["pdf_zip_base64"] is None
    assert record.response_json == '{"state": "original"}'


def test_consultar_guia_without_ticket_does_not_reconcile_or_invent_artifacts(monkeypatch):
    from plugins.gre.backend.services import artifacts, documents
    record = SimpleNamespace(domain_kind="GRE", domain_id="gre-id")
    document = SimpleNamespace(id="gre-id", ticket=None, tax_status="PENDING", cdr_code=None, cdr_description=None, cdr_observations_json=None)
    monkeypatch.setattr(documents, "get_document", lambda db, **kw: document)
    monkeypatch.setattr(documents, "reconcile_document", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not reconcile")))
    monkeypatch.setattr(artifacts, "read", lambda *a: None)
    response = orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), record, normalize(CONSULT_GRE))
    assert response["aceptada_por_sunat"] is False
    assert response["sunat_ticket_numero"] == ""
    assert response["sunat_responsecode"] is None
    assert response["xml_zip_base64"] is None and response["cdr_zip_base64"] is None


def test_consultar_guia_rejects_missing_domain_identity():
    record = SimpleNamespace(domain_kind=None, domain_id=None)
    with pytest.raises(LookupError, match="Guía no encontrada"):
        orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), record, normalize(CONSULT_GRE))


class _Result:
    def __init__(self, count): self.count = count
    def scalar(self): return self.count


class _Bind:
    def __init__(self, count): self.count, self.sql = count, []
    def execute(self, statement):
        self.sql.append(str(statement)); return _Result(self.count if len(self.sql) == 1 else 0)


def test_queue_downgrade_fails_before_ddl_when_incompatible_rows_exist():
    migration = importlib.import_module("plugins.fiscal_queue.migrations.0004_external_document_jobs")
    bind = _Bind(1)
    with pytest.raises(RuntimeError, match="Drene"):
        migration.downgrade(SimpleNamespace(connection=lambda: bind))
    assert len(bind.sql) == 1


def test_queue_downgrade_restores_0003_constraints_without_deleting_rows():
    migration = importlib.import_module("plugins.fiscal_queue.migrations.0004_external_document_jobs")
    bind = _Bind(0)
    migration.downgrade(SimpleNamespace(connection=lambda: bind))
    sql = " ".join(bind.sql)
    assert "ANNULMENT_TICKET_STATUS" in sql and "FISCAL_ANNULMENT" in sql
    assert "EXTERNAL_DOCUMENT_RECONCILIATION" not in " ".join(bind.sql[1:])
    assert not any("DELETE" in statement.upper() for statement in bind.sql)
