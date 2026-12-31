from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plugins.ventas.facturacion.backend.services.document_preview import (
    PreviewSnapshotInvalid,
    PreviewSnapshotMissing,
    build_credit_note_preview,
    build_debit_note_preview,
    build_emission_preview,
    certificate_metadata,
    extract_certificate_legal_name,
    parse_snapshot,
)


def certificate(**overrides):
    values = dict(  # noqa: C408
        ruc="10180103126",
        subject="O=ARMAS QUEZADA TITO MILTON,CN=TITO,L=PE",
        issuer="SUNAT",
        serial="01AB",
        not_before=datetime(2026, 1, 1, tzinfo=UTC),
        not_after=datetime(2027, 1, 1, tzinfo=UTC),
        fingerprint_sha256="a" * 64,
        sol_user="SECRET",
        filename="private.p12",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def emission(**overrides):
    values = dict(  # noqa: C408
        document_type="FACTURA",
        document_series="F001",
        document_number=20,
        environment="BETA",
        status="ACCEPTED",
        sunat_code="0",
        sunat_description="El comprobante fue aceptado",
        cdr_response_code="0",
        cdr_description="Aceptado",
        created_at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC),
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def payload():
    return {
        "document": {
            "type": "invoice",
            "serie": "F001",
            "number": 20,
            "currency": "PEN",
            "issue_date": "2026-12-04",
        },
        "issuer": {
            "ruc": "10180103126",
            "legal_name": "ARMAS QUEZADA TITO MILTON",
            "address": {"direccion": "AV. SIEMPRE VIVA 123", "distrito": "LIMA"},
        },
        "customer": {
            "document_type": "6",
            "document_number": "20123456789",
            "legal_name": "CLIENTE BETA PRUEBA",
            "address": "CALLE CLIENTE 456",
        },
        "items": [
            {
                "description": "PRUEBA 0073 DOMINIO FISCAL",
                "quantity": 1,
                "unit_value": 1.0,
                "subtotal": 1.0,
                "igv": 0.18,
                "total": 1.18,
                "tax_rate": 18,
                "tax_affectation_code": "10",
            }
        ],
        "totals": {"taxable": 1.0, "igv": 0.18, "total": 1.18},
    }


def test_parse_snapshot_distinguishes_missing_from_invalid():
    with pytest.raises(PreviewSnapshotMissing):
        parse_snapshot(None)
    with pytest.raises(PreviewSnapshotInvalid):
        parse_snapshot("not-json")
    with pytest.raises(PreviewSnapshotInvalid):
        parse_snapshot("[]")
    assert parse_snapshot('{"document": {}}') == {"document": {}}


def test_emission_preview_uses_immutable_payload_and_fiscal_values():
    preview = build_emission_preview(emission(), payload(), certificate_metadata(certificate()))

    assert preview.kind == "invoice"
    assert preview.document.formatted_number == "F001-00000020"
    assert str(preview.document.issue_date) == "2026-12-04"
    assert preview.document.currency == "PEN"
    assert preview.issuer.legal_name == "ARMAS QUEZADA TITO MILTON"
    assert preview.issuer.address == "AV. SIEMPRE VIVA 123, LIMA"
    assert preview.customer.legal_name == "CLIENTE BETA PRUEBA"
    assert preview.items[0].description == "PRUEBA 0073 DOMINIO FISCAL"
    assert preview.totals.total == pytest.approx(1.18)
    assert preview.status.tax_status == "ACCEPTED"
    assert preview.status.cdr_code == "0"


def test_certificate_identity_precedes_snapshot_identity():
    preview = build_emission_preview(
        emission(),
        payload(),
        certificate_metadata(
            certificate(
                ruc="20999999999",
                subject="/C=PE/O=EMISOR DEL CERTIFICADO/CN=EMISOR",
            )
        ),
    )

    assert preview.issuer.ruc == "20999999999"
    assert preview.issuer.legal_name == "EMISOR DEL CERTIFICADO"


def test_certificate_metadata_never_exposes_secrets():
    metadata = certificate_metadata(certificate())

    assert metadata is not None
    assert metadata.legal_name == "ARMAS QUEZADA TITO MILTON"
    assert metadata.fingerprint_sha256 == "a" * 64
    rendered = metadata.model_dump()
    assert "sol_user" not in rendered
    assert "filename" not in rendered


def test_certificate_legal_name_falls_back_to_cn():
    assert extract_certificate_legal_name("CN=EMPRESA DEMO,L=PE") == "EMPRESA DEMO"
    assert extract_certificate_legal_name("O=RAZON SOCIAL,CN=EMPRESA") == "RAZON SOCIAL"
    assert (
        extract_certificate_legal_name(
            "/C=PE/ST=LA LIBERTAD/L=LA ESPERANZA/O=ARMAS QUEZADA TITO MILTON/organizationIdentifier=NTRPE-10180103126/CN=||USO TRIBUTARIO|| ARMAS QUEZADA TITO MILTON"
        )
        == "ARMAS QUEZADA TITO MILTON"
    )
    assert extract_certificate_legal_name(None) is None


def test_certificate_is_optional():
    preview = build_emission_preview(emission(), payload())
    assert preview.certificate is None
    assert preview.issuer.ruc == "10180103126"


def note(**overrides):
    values = dict(  # noqa: C408
        series="FC01",
        number=3,
        environment="BETA",
        currency="PEN",
        transport_status="DELIVERED",
        tax_status="ACCEPTED",
        cdr_code="0",
        response_json='{"ticket": "T-1", "cdr_description": "Aceptada"}',
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def note_snapshot(document_type="credit_note", series="FC01", number=3):
    value = payload()
    value["document"] = {
        "type": document_type,
        "serie": series,
        "number": number,
        "currency": "PEN",
        "issue_date": "2026-12-05",
    }
    value["reference"] = {
        "document_type": "01",
        "serie": "F001",
        "number": 20,
        "reason_code": "01",
        "reason": "ANULACION DE LA OPERACION",
    }
    value["items"] = [
        {
            "description": "PRUEBA 0073 DOMINIO FISCAL",
            "quantity": 1,
            "unit_value": 1.0,
            "subtotal": 1.0,
            "igv": 0.18,
            "total": 1.18,
            "tax_rate": 18,
            "tax_affectation_code": "10",
        }
    ]
    return value


def test_credit_note_preview_references_affected_document():
    preview = build_credit_note_preview(note(), note_snapshot())

    assert preview.kind == "credit_note"
    assert preview.document.formatted_number == "FC01-00000003"
    assert preview.reference is not None
    assert preview.reference.formatted_number == "F001-00000020"
    assert preview.reference.reason_code == "01"
    assert preview.status.ticket == "T-1"


def test_debit_note_preview_is_distinct_kind():
    preview = build_debit_note_preview(
        note(series="FD01", number=4),
        note_snapshot(document_type="debit_note", series="FD01", number=4),
    )
    assert preview.kind == "debit_note"
    assert preview.document.formatted_number == "FD01-00000004"
