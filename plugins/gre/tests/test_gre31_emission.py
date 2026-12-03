from __future__ import annotations

import json

import pytest

from plugins.gre.backend.models import GreSeries
from plugins.gre.backend.services import artifacts, documents, series
from plugins.gre.tests.conftest import ReadyClient
from plugins.gre.tests.helpers import despatch31_request, emit_result


@pytest.fixture()
def document_root(tmp_path, monkeypatch):
    root = tmp_path / "storage" / "sunat" / "gre"
    monkeypatch.setattr(artifacts, "ROOT", root)
    return root


def _series(db, tenant_id):
    series.create_series(
        db,
        tenant_id=tenant_id,
        environment_value="BETA",
        document_type="31",
        series="V001",
    )


def test_transportista31_reserves_once_and_passes_full_snapshot(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []

    def fake_emit(payload, **_):
        calls.append(payload)
        return emit_result("TICKET-GRE31-SINTETICO")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", fake_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="gre31-emit-1",
        request=despatch31_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.document_type == "31"
    assert document.series == "V001"
    assert document.number == 1
    assert document.transport_status == "SENT"
    assert document.ticket == "TICKET-GRE31-SINTETICO"
    assert document.xml_path and document.zip_path
    assert document.cdr_path is None

    assert len(calls) == 1
    payload = calls[0]
    assert payload["document_type"] == "31"
    assert payload["sender"]["doc_number"] == "20111111111"
    assert payload["vehicle"]["plate"] == "ABC123"
    assert payload["driver"]["doc_number"] == "12345678"
    assert payload["shipment"]["indicators"] == ["SUNAT_Envio_IndicadorRetornoVehiculoVacio"]

    repeated = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="gre31-emit-1",
        request=despatch31_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    assert repeated.id == document.id
    assert repeated.number == document.number
    assert len(calls) == 1
    assert db.query(GreSeries).filter_by(series="V001").one().next_number == 2


def test_transportista31_conditional_parties_are_preserved(db, certificate, document_root, monkeypatch):
    _series(db, certificate["tenant_id"])
    calls = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: (calls.append(payload), emit_result())[1],
    )
    request = despatch31_request(
        subcontractor={
            "doc_type": "6",
            "doc_number": "20555555555",
            "name": "SUBCONTRATISTA PRUEBA SAC",
        },
        payer={
            "doc_type": "6",
            "doc_number": "20444444444",
            "name": "PAGADOR PRUEBA SAC",
        },
    )
    request["shipment"]["indicators"] = [
        "SUNAT_Envio_IndicadorTrasporteSubcontratado",
        "SUNAT_Envio_IndicadorPagadorFlete_Tercero",
    ]

    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="gre31-conditional",
        request=request,
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.transport_status == "SENT"
    snapshot = json.loads(document.snapshot_json)
    assert snapshot["subcontractor"]["doc_number"] == "20555555555"
    assert snapshot["payer"]["doc_number"] == "20444444444"
    assert calls[0]["subcontractor"]["doc_number"] == "20555555555"


def test_transportista31_rejects_unknown_indicator_and_missing_conditional_party(
    db, certificate
):
    _series(db, certificate["tenant_id"])
    unknown = despatch31_request()
    unknown["shipment"]["indicators"] = ["SUNAT_Envio_IndicadorInventado"]
    with pytest.raises(ValueError):
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="gre31-bad-indicator",
            request=unknown,
            emit=False,
            preflight_client=ReadyClient(),
        )

    missing = despatch31_request()
    missing["shipment"]["indicators"] = ["SUNAT_Envio_IndicadorTrasporteSubcontratado"]
    with pytest.raises(ValueError):
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="gre31-missing-subcontractor",
            request=missing,
            emit=False,
            preflight_client=ReadyClient(),
        )


def test_transportista31_production_remains_blocked(db, certificate):
    series.create_series(
        db,
        tenant_id=certificate["tenant_id"],
        environment_value="PRODUCTION",
        document_type="31",
        series="V001",
    )
    from plugins.gre.backend.errors import GreNotReady

    with pytest.raises(GreNotReady) as error:
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="gre31-production",
            request=despatch31_request(environment="PRODUCTION"),
            emit=True,
            preflight_client=ReadyClient(),
        )
    assert error.value.code == "GRE_PRODUCTION_NOT_READY"
