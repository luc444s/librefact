from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from plugins.fiscal_annulments.backend.preview import build_annulment_preview
from plugins.ventas.facturacion.backend.services.document_preview import (
    PreviewSnapshotInvalid,
    certificate_metadata,
)


def annulment(**overrides):
    values = dict(
        id="annulment-1",
        tenant_id="tenant-a",
        issuer_ruc="10180103126",
        environment="BETA",
        communication_type="RA",
        generation_date=date(2026, 12, 4),
        sequence=3,
        identifier="RA-20261204-003",
        original_document_type="01",
        original_series="F001",
        original_number=20,
        original_issued_at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC),
        reason_code="01",
        reason="ERROR EN LA EMISION",
        transport_status="SENT",
        tax_status="ACCEPTED",
        ticket="T-RA-1",
        cdr_code="0",
        cdr_description="Aceptada",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def snapshot():
    return {
        "id": "emission-1",
        "type": "01",
        "series": "F001",
        "number": 20,
        "issued_at": "2026-12-04T10:00:00+00:00",
        "environment": "BETA",
        "issuer": {
            "ruc": "10180103126",
            "legal_name": "ARMAS QUEZADA TITO MILTON",
            "trade_name": None,
        },
        "customer": {
            "document_type": "6",
            "document_number": "20123456789",
            "legal_name": "CLIENTE BETA PRUEBA",
            "address": "CALLE CLIENTE 456",
        },
        "totals": {"taxable": 1.0, "igv": 0.18, "total": 1.18},
    }


def test_annulment_preview_is_a_constancia_not_an_invoice():
    preview = build_annulment_preview(annulment(), snapshot())

    assert preview.kind == "annulment"
    assert preview.annulment is not None
    assert preview.annulment.identifier == "RA-20261204-003"
    assert preview.annulment.communication_type == "RA"
    assert preview.annulment.tax_status == "ACCEPTED"
    assert preview.document.formatted_number == "F001-00000020"
    assert preview.items == []
    assert preview.reference is not None
    assert preview.reference.formatted_number == "F001-00000020"
    assert preview.reference.reason == "ERROR EN LA EMISION"
    assert preview.totals.total == pytest.approx(1.18)


def test_annulment_preview_carries_non_secret_certificate_metadata():
    certificate = SimpleNamespace(
        ruc="10180103126",
        subject="O=ARMAS QUEZADA TITO MILTON,CN=TITO",
        issuer="SUNAT",
        serial="01AB",
        not_before=datetime(2026, 1, 1, tzinfo=UTC),
        not_after=datetime(2027, 1, 1, tzinfo=UTC),
        fingerprint_sha256="b" * 64,
        sol_user="SECRET",
        filename="private.p12",
    )
    preview = build_annulment_preview(
        annulment(), snapshot(), certificate_metadata(certificate)
    )

    assert preview.certificate is not None
    assert preview.certificate.legal_name == "ARMAS QUEZADA TITO MILTON"
    assert "sol_user" not in preview.certificate.model_dump()
    assert "filename" not in preview.certificate.model_dump()


def test_annulment_rejects_invalid_snapshot():
    with pytest.raises(PreviewSnapshotInvalid):
        build_annulment_preview(annulment(), {"issuer": {}})
