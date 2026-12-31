from __future__ import annotations

import base64
import json
import struct
from datetime import UTC, datetime
from types import SimpleNamespace

from plugins.ventas.facturacion.backend.services import document_preview
from plugins.ventas.facturacion.backend.services.fiscal_pdf import (
    render_fiscal_document_pdf,
)
from plugins.ventas.facturacion.backend.services.fiscal_qr import (
    build_qr_payload,
    extract_digest_value,
    validate_qr_payload,
)

SIGNED_XML = (
    b'<Invoice xmlns:ds="http://www.w3.org/2000/09/xmldsig#">'
    b"<ds:Signature><ds:SignedInfo><ds:Reference>"
    b"<ds:DigestValue>AbCdEf1234567890==</ds:DigestValue>"
    b"</ds:Reference></ds:SignedInfo></ds:Signature></Invoice>"
)
DIGEST = "AbCdEf1234567890=="


def emission(**overrides):
    values = {
        'document_type': "FACTURA",
        'document_series': "F001",
        'document_number': 1278,
        'environment': "PRODUCTION",
        'status': "ACCEPTED",
        'sunat_code': "0",
        'sunat_description': "Aceptado",
        'cdr_response_code': "0",
        'cdr_description': "Aceptado",
        'created_at': datetime(2026, 12, 4, 10, 0, tzinfo=UTC),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def payload(**overrides):
    value = {
        "document": {
            "type": "invoice",
            "serie": "F001",
            "number": 1278,
            "currency": "PEN",
            "issue_date": "2026-12-04",
        },
        "issuer": {
            "ruc": "10180103126",
            "legal_name": "ARMAS QUEZADA TITO MILTON",
            "address": {"direccion": "AV. SIEMPRE VIVA 123"},
        },
        "customer": {
            "document_type": "6",
            "document_number": "20123456789",
            "legal_name": "CLIENTE BETA PRUEBA",
        },
        "items": [
            {
                "description": "SERVICIO",
                "quantity": 1,
                "unit_value": 100.0,
                "subtotal": 100.0,
                "igv": 18.0,
                "total": 118.0,
                "tax_rate": 18,
                "tax_affectation_code": "10",
            }
        ],
        "totals": {"taxable": 100.0, "igv": 18.0, "total": 118.0},
    }
    value.update(overrides)
    return value


def note(**overrides):
    values = {
        'series': "FC01",
        'number': 3,
        'environment': "BETA",
        'currency': "PEN",
        'transport_status': "DELIVERED",
        'tax_status': "ACCEPTED",
        'cdr_code': "0",
        'response_json': '{"ticket": "T-1"}',
        'xml_path': None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def note_snapshot(*, document_type="credit_note", series="FC01", number=3):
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
        "number": 1278,
        "reason_code": "01",
        "reason": "ANULACION DE LA OPERACION",
    }
    return value


def test_payload_has_exact_ten_fields_and_trailing_pipe():
    preview = document_preview.build_emission_preview(
        emission(), payload(), digest_value=DIGEST
    )
    assert preview.qr is not None
    assert preview.qr.payload == (
        "10180103126|01|F001|00001278|118.00|18.00|04/12/2026|6|20123456789|"
        f"{DIGEST}|"
    )
    assert preview.qr.payload.count("|") == 10
    assert validate_qr_payload(preview.qr.payload) is True
    assert preview.qr.png_base64


def test_boleta_payload_uses_sunat_code_03():
    preview = document_preview.build_emission_preview(
        emission(
            document_type="BOLETA",
            document_series="B001",
            document_number=5,
        ),
        payload(
            document={
                "type": "boleta",
                "serie": "B001",
                "number": 5,
                "currency": "PEN",
                "issue_date": "2026-12-04",
            }
        ),
        digest_value=DIGEST,
    )
    assert preview.qr is not None
    assert preview.qr.payload.split("|")[:4] == ["10180103126", "03", "B001", "00000005"]


def test_credit_note_and_debit_note_payloads():
    credit = document_preview.build_credit_note_preview(
        note(),
        note_snapshot(),
        digest_value=DIGEST,
    )
    assert credit.qr is not None
    fields = credit.qr.payload.split("|")
    assert len(fields) == 11 and fields[-1] == ""
    assert fields[:4] == ["10180103126", "07", "FC01", "00000003"]
    assert fields[9] == DIGEST

    debit = document_preview.build_debit_note_preview(
        note(series="FD01", number=4),
        note_snapshot(document_type="debit_note", series="FD01", number=4),
        digest_value=DIGEST,
    )
    assert debit.qr is not None
    fields = debit.qr.payload.split("|")
    assert fields[:4] == ["10180103126", "08", "FD01", "00000004"]
    assert fields[9] == DIGEST


def test_extract_digest_value_supports_any_namespace_prefix():
    xml = (
        b'<Invoice xmlns:foo="urn:example"><foo:Signature><foo:SignedInfo>'
        b"<foo:Reference><foo:DigestValue>XyZ+/=</foo:DigestValue>"
        b"</foo:Reference></foo:SignedInfo></foo:Signature></Invoice>"
    )
    assert extract_digest_value(xml) == "XyZ+/="
    assert extract_digest_value("<Root><DigestValue>Plain==</DigestValue></Root>") == "Plain=="
    assert extract_digest_value(b"<Root/>") is None
    assert extract_digest_value(None) is None


def test_builder_accepts_signed_xml_and_no_xml_yields_no_qr():
    preview = document_preview.build_emission_preview(
        emission(), payload(), signed_xml=SIGNED_XML
    )
    assert preview.qr is not None
    assert preview.qr.payload.endswith(f"|{DIGEST}|")

    without_xml = document_preview.build_emission_preview(emission(), payload())
    assert without_xml.qr is None


def test_png_is_valid_and_decodable():
    preview = document_preview.build_emission_preview(
        emission(), payload(), digest_value=DIGEST
    )
    assert preview.qr is not None
    png = base64.b64decode(preview.qr.png_base64, validate=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", png[16:24])
    assert width > 100 and height > 100


def test_preview_with_persisted_signed_xml_includes_qr(tmp_path):
    xml_path = tmp_path / "signed.xml"
    xml_path.write_bytes(SIGNED_XML)
    entity = emission(
        id="emission-1",
        tenant_id="tenant-1",
        xml_path=str(xml_path),
        request_payload=json.dumps(payload()),
    )

    class _DB:
        def __init__(self):
            self.values = [entity, None]

        def scalar(self, _statement):
            return self.values.pop(0)

    preview = document_preview.emission_preview(
        _DB(), tenant_id="tenant-1", emission_id="emission-1"
    )
    assert preview.qr is not None
    assert preview.qr.payload.endswith(f"|{DIGEST}|")


def test_build_qr_payload_returns_none_without_digest_or_with_incomplete_data():
    assert (
        build_qr_payload(
            issuer_ruc="10180103126",
            document_type="FACTURA",
            series="F001",
            number=1,
            total=118,
            igv=18,
            issue_date="2026-12-04",
            customer_document_type="6",
            customer_document_number="20123456789",
            digest_value=None,
        )
        is None
    )


def test_fiscal_pdf_renders_with_and_without_qr():
    with_qr = document_preview.build_emission_preview(
        emission(), payload(), digest_value=DIGEST
    )
    without_qr = document_preview.build_emission_preview(emission(), payload())
    assert render_fiscal_document_pdf(with_qr).startswith(b"%PDF")
    assert render_fiscal_document_pdf(without_qr).startswith(b"%PDF")
