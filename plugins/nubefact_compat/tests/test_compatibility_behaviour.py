import base64
import importlib
import json
from types import SimpleNamespace

import pytest

from plugins.nubefact_compat.backend.services import auth, orchestrator, order_bridge
from plugins.nubefact_compat.backend.services.contract import digest, dumps, normalize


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


def test_response_starts_with_human_summary_before_base64_artifacts():
    response = order_bridge.response_base(
        {"tipo_de_comprobante": 2, "serie": "B001", "numero": 19510},
        status="ACCEPTED",
    )

    assert list(response)[:3] == ["exito", "mensaje", "aceptada_por_sunat"]
    assert response["exito"] is True
    assert response["mensaje"] == "Comprobante B001-19510 aceptado por SUNAT"
    assert list(response).index("mensaje") < list(response).index("xml_zip_base64")


@pytest.mark.parametrize(
    "header",
    [
        'Token token="selector.secret"',
        "Token token=selector.secret",
        "Token selector.secret",
        'token TOKEN="selector.secret"',
    ],
)
def test_authorization_accepts_common_legacy_token_formats(header):
    assert auth.parse_authorization(header) == "selector.secret"


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (None, "No se recibió el encabezado Authorization"),
        ("Bearer selector.secret", "Formato Bearer no compatible"),
        ('Token token="selector.secret', "no contiene una credencial válida"),
        ("selector. secret", "contiene espacios"),
    ],
)
def test_authorization_errors_explain_the_invalid_format(header, message):
    with pytest.raises(auth.AuthenticationError, match=message):
        auth.parse_authorization(header)


def test_order_bridge_keeps_series_number_customer_and_items(monkeypatch):
    data = normalize(INVOICE)
    captured = []

    class FakeDb:
        def add(self, value):
            captured.append(value)

        def flush(self):
            return None

    monkeypatch.setattr(order_bridge, "find_order_by_identity", lambda *a, **k: None)
    monkeypatch.setattr(
        order_bridge,
        "_series",
        lambda *a, **k: SimpleNamespace(id="series-id", next_number=1),
    )
    monkeypatch.setattr(
        order_bridge, "_first_user", lambda *a: SimpleNamespace(id="user-id")
    )
    order = order_bridge.create_order_from_nubefact(
        FakeDb(), SimpleNamespace(tenant_id="tenant"), data
    )

    assert order.document_series == "FFF1"
    assert order.document_number == 1
    assert order.document_full_number == "FFF1-1"
    assert order.customer_name == "CLIENTE"
    assert order.customer_document_number == "20100070970"
    assert order.status == "CONFIRMED"
    assert order.created_by == "user-id"
    assert order.items[0].description == "PRODUCTO"
    assert order.items[0].tax_amount == 18.0
    assert order.items[0].line_total == 118.0
    assert captured == [order]


def _emission(data, *, status="ACCEPTED", payload=None):
    epoch = "2026-11-04T00:00:00+00:00"
    return SimpleNamespace(
        id="emission-id",
        tenant_id="tenant",
        order_id="order-id",
        document_type="FACTURA",
        document_series="FFF1",
        document_number=1,
        status=status,
        environment="BETA",
        request_payload=dumps(payload or order_bridge.document_view(data)),
        cdr_zip_base64=None,
        cdr_response_code="0" if status == "ACCEPTED" else None,
        cdr_description="ACEPTADO" if status == "ACCEPTED" else None,
        cdr_observations_json=None,
        sunat_description=None,
        sunat_code=None,
        sunat_error_message=None,
        xml_signed_hash=None,
        xml_path=None,
        xml_filename=None,
        created_at=epoch,
        updated_at=epoch,
    )


def _db():
    return SimpleNamespace(get_bind=lambda: None, add=lambda value: None, flush=lambda: None)


def test_replay_returns_current_emission_without_emitting(monkeypatch):
    data = normalize(INVOICE)
    emission = _emission(data)
    monkeypatch.setattr(orchestrator, "find_emission_by_identity", lambda *a: emission)
    monkeypatch.setattr(
        orchestrator,
        "create_order_from_nubefact",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not create")),
    )
    response = orchestrator._emit_document(_db(), SimpleNamespace(tenant_id="tenant", environment="BETA"), data)
    assert response["aceptada_por_sunat"] is True
    assert response["sunat_responsecode"] == "0"


def test_replay_with_different_content_conflicts(monkeypatch):
    data = normalize(INVOICE)
    emission = _emission(data, payload={**order_bridge.document_view(data), "totals": {"total": 999}})
    monkeypatch.setattr(orchestrator, "find_emission_by_identity", lambda *a: emission)
    with pytest.raises(orchestrator.CompatibilityConflict):
        orchestrator._emit_document(_db(), SimpleNamespace(tenant_id="tenant", environment="BETA"), data)


def test_consult_uses_emission_and_only_reconciles_unknown(monkeypatch):
    data = normalize(CONSULT)
    emission = _emission(normalize(INVOICE), status="UNKNOWN")
    calls = []

    class FakeDb:
        def get_bind(self):
            return None

    class FakeEmissions:
        @staticmethod
        def reconcile_emission(db, **kwargs):
            calls.append(kwargs["emission_id"])
            emission.status = "ACCEPTED"
            emission.cdr_response_code = "0"
            return emission

    import plugins.ventas.facturacion.backend.services.emissions as emissions_module

    monkeypatch.setattr(orchestrator, "find_emission_by_identity", lambda *a: emission)
    monkeypatch.setattr(emissions_module, "reconcile_emission", FakeEmissions.reconcile_emission)
    response = orchestrator._consult_document(FakeDb(), SimpleNamespace(tenant_id="tenant"), data)
    assert calls == ["emission-id"]
    assert response["aceptada_por_sunat"] is True


def test_annulment_delegates_to_existing_fiscal_service(monkeypatch):
    data = normalize(ANNUL)
    emission = _emission(normalize(INVOICE))
    calls = []
    item = SimpleNamespace(id="annul-id", tax_status="PENDING", ticket="T", cdr_description=None, cdr_code=None, cdr_zip_base64=None)
    from plugins.fiscal_annulments.backend.services import annulments

    monkeypatch.setattr(orchestrator, "find_emission_by_identity", lambda *a: emission)
    monkeypatch.setattr(annulments, "create", lambda db, **kw: calls.append(("create", kw)) or item)
    monkeypatch.setattr(annulments, "transmit", lambda db, value: calls.append(("transmit", value.id)) or value)
    response = orchestrator._annul(_db(), SimpleNamespace(tenant_id="tenant", environment="BETA"), data)
    assert calls[0][1]["original_document_id"] == "emission-id"
    assert calls[0][1]["idempotency_key"] == "nubefact:annulment:01:FFF1:1"
    assert calls[1] == ("transmit", "annul-id")
    assert response["sunat_ticket_numero"] == "T"


def test_note_creation_uses_existing_credit_service_and_identity_key(monkeypatch):
    from plugins.nubefact_compat.backend.services import note_bridge
    from plugins.ventas.facturacion.backend.credit_notes import service as credit_notes

    raw = {
        "operacion": "generar_comprobante", "tipo_de_comprobante": 3, "serie": "FC01", "numero": "7",
        "fecha_de_emision": "04-11-2026", "cliente_tipo_de_documento": 6,
        "cliente_numero_de_documento": "20100070970", "cliente_denominacion": "CLIENTE",
        "documento_que_se_modifica_tipo": 1, "documento_que_se_modifica_serie": "FFF1",
        "documento_que_se_modifica_numero": 1, "tipo_de_nota_de_credito": 1,
        "motivo": "ANULACION", "items": [{"descripcion": "PRODUCTO", "cantidad": "1", "total": "118"}],
    }
    data = normalize(raw)
    emission = _emission(normalize(INVOICE))
    calls = []
    note = SimpleNamespace(id="note-id", payload_hash="hash", tax_status="PENDING")

    monkeypatch.setattr(note_bridge, "find_emission_by_reference", lambda *a: emission)
    monkeypatch.setattr(note_bridge, "find_note_by_identity", lambda *a: None)
    monkeypatch.setattr(note_bridge, "build_request", lambda *a: {"affected_document_id": "emission-id", "series": "FC01", "reason_code": "01", "reason": "ANULACION"})
    monkeypatch.setattr(note_bridge, "_ensure_sequence", lambda *a, **k: None)
    monkeypatch.setattr(credit_notes, "create", lambda db, **kw: calls.append(kw) or note)
    result = note_bridge.create_note_from_nubefact(_db(), SimpleNamespace(tenant_id="tenant", environment="BETA"), data)
    assert result is note
    assert calls[0]["idempotency_key"] == "nubefact:07:FC01:7"
    assert calls[0]["request"]["affected_document_id"] == "emission-id"


def test_external_fiscal_worker_is_removed():
    from plugins.fiscal_queue.backend.services import executor, queue

    assert not hasattr(queue, "enqueue_external_document_reconciliation")
    assert not hasattr(executor, "_execute_external_document")


def test_nubefact_response_shape_preserves_nulls_links_hash_qr_and_zip():
    result = {"success": True, "cdr_code": "0", "cdr_description": "ACEPTADO", "cdr_zip_base64": "Q0RS", "xml_zip_base64": "WE1M", "pdf_zip_base64": "UERG", "hash": "HASH", "qr": "QR", "enlace": "https://example.test/doc"}
    response = orchestrator._base(INVOICE, status="ACCEPTED")
    assert response["sunat_note"] is None
    assert response["aceptada_por_sunat"] is True
    assert (response["codigo_hash"], response["cadena_para_codigo_qr"]) == (None, None)
    assert (response["cdr_zip_base64"], response["xml_zip_base64"], response["pdf_zip_base64"]) == (None, None, None)
    assert response["enlace"] == ""


def test_gre_annulment_is_explicitly_rejected():
    data = {**normalize(ANNUL), "tipo_de_comprobante": 7, "serie": "TTT1"}
    with pytest.raises(orchestrator.CompatibilityConflict, match="GRE"):
        orchestrator._annul(_db(), SimpleNamespace(), data)


def test_consultar_guia_reconciles_with_ticket_and_builds_real_artifacts(monkeypatch):
    from plugins.gre.backend.services import artifacts, documents
    document = SimpleNamespace(id="gre-id", ticket="gre-ticket", tax_status="PENDING", cdr_code=None, cdr_description=None, cdr_observations_json=None)
    calls = []
    monkeypatch.setattr(orchestrator, "_find_gre_document", lambda *a: document)
    def reconcile(db, **kw):
        calls.append(kw["document_id"])
        document.tax_status = "ACCEPTED_WITH_OBSERVATIONS"
        document.cdr_code = "0"
        document.cdr_description = "ACEPTADO CON OBSERVACIONES"
        document.cdr_observations_json = json.dumps({"observations": ["OBS 1", "OBS 2"]})
        return document
    monkeypatch.setattr(documents, "reconcile_document", reconcile)
    monkeypatch.setattr(artifacts, "read", lambda doc, kind: ("f.zip", "application/zip", b"XML") if kind == "zip" else ("R.zip", "application/zip", b"CDR"))
    response = orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), normalize(CONSULT_GRE))
    assert calls == ["gre-id"]
    assert response["aceptada_por_sunat"] is True
    assert response["sunat_ticket_numero"] == "gre-ticket"
    assert response["sunat_responsecode"] == "0"
    assert response["sunat_note"] == "OBS 1\nOBS 2"
    assert response["xml_zip_base64"] == base64.b64encode(b"XML").decode()
    assert response["cdr_zip_base64"] == base64.b64encode(b"CDR").decode()
    assert response["pdf_zip_base64"] is None


def test_consultar_guia_without_ticket_does_not_reconcile_or_invent_artifacts(monkeypatch):
    from plugins.gre.backend.services import artifacts, documents
    document = SimpleNamespace(id="gre-id", ticket=None, tax_status="PENDING", cdr_code=None, cdr_description=None, cdr_observations_json=None)
    monkeypatch.setattr(orchestrator, "_find_gre_document", lambda *a: document)
    monkeypatch.setattr(documents, "reconcile_document", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not reconcile")))
    monkeypatch.setattr(artifacts, "read", lambda *a: None)
    response = orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), normalize(CONSULT_GRE))
    assert response["aceptada_por_sunat"] is False
    assert response["sunat_ticket_numero"] == ""
    assert response["sunat_responsecode"] is None
    assert response["xml_zip_base64"] is None and response["cdr_zip_base64"] is None


def test_consultar_guia_rejects_missing_domain_identity(monkeypatch):
    monkeypatch.setattr(orchestrator, "_find_gre_document", lambda *a: None)
    with pytest.raises(LookupError, match="Guía no encontrada"):
        orchestrator._consult_gre(SimpleNamespace(), SimpleNamespace(tenant_id="tenant"), normalize(CONSULT_GRE))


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
