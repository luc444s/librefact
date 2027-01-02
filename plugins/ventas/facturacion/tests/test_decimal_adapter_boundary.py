from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from plugins.ventas.facturacion.backend.services import adapter_client, sales_mapper


class _Database:
    def scalar(self, _statement):
        return SimpleNamespace(
            ruc="10180103126",
            subject="/C=PE/O=EMISOR/OU=10180103126",
        )


def _order(*, document_type="BOLETA", customer_document_number="VARIOS"):
    item = SimpleNamespace(
        product_id=None,
        product_code=None,
        sunat_product_code=None,
        sunat_product_scheme=None,
        description="Servicio",
        unit_code="NIU",
        unit_scheme="SUNAT_03",
        quantity=Decimal("1"),
        unit_value=Decimal("100"),
        unit_price=Decimal("118"),
        discount_amount=Decimal("0"),
        tax_affectation_code="10",
        subtotal=Decimal("100"),
        tax_amount=Decimal("18"),
        line_total=Decimal("117.99"),
        tax_rate=Decimal("18"),
    )
    return SimpleNamespace(
        tenant_id="tenant-1",
        document_type=document_type,
        customer_document_number=customer_document_number,
        customer_name="CLIENTE",
        customer_address="",
        document_series="B001" if document_type == "BOLETA" else "F001",
        document_number=1,
        order_date=date(2026, 12, 4),
        items=[item],
    )


def test_sales_mapper_uses_decimal_and_normalizes_varios_boleta():
    with patch.dict("os.environ", {"LIBREFACT_SUNAT_RUC": "10180103126"}, clear=True):
        payload = sales_mapper.map_order_to_adapter_payload(_Database(), order=_order())
    assert payload["customer"]["document_number"] == "00000000"
    assert payload["totals"]["total"] == Decimal("117.99")
    encoded = sales_mapper.dumps(payload)
    assert json.loads(encoded)["totals"]["total"] == 117.99


def test_invoice_keeps_ruc_and_rejects_short_document():
    try:
        with patch.dict("os.environ", {"LIBREFACT_SUNAT_RUC": "10180103126"}, clear=True):
            sales_mapper.map_order_to_adapter_payload(
                _Database(),
                order=_order(document_type="FACTURA", customer_document_number="VARIOS"),
            )
    except ValueError as exc:
        assert "RUC" in str(exc)
    else:
        raise AssertionError("La factura debe exigir RUC de 11 dígitos")


def test_adapter_client_serializes_decimal_as_json_number():
    kwargs = adapter_client._json_payload({"totals": {"total": Decimal("117.99")}})
    assert "content" in kwargs
    assert kwargs["headers"]["Content-Type"] == "application/json"
    body = kwargs["content"].decode("utf-8")
    assert json.loads(body)["totals"]["total"] == 117.99
    assert '"117.99"' not in body
