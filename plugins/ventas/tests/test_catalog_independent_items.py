from __future__ import annotations

import pytest

from plugins.ventas.backend.schemas.orders import SalesOrderItemCreateRequest
from plugins.ventas.backend.services.orders import _snapshot_item


def test_api_item_does_not_require_product_id() -> None:
    item = SalesOrderItemCreateRequest(
        description="Consultoría",
        unit_code="ZZ",
        quantity=2,
        unit_price=118,
        tax_rate=18,
    )

    snapshot = _snapshot_item(item.model_dump())

    assert snapshot["product_id"] is None
    assert snapshot["description"] == "Consultoría"
    assert snapshot["unit_code"] == "ZZ"
    assert snapshot["unit_value"] == 100
    assert snapshot["subtotal"] == 200
    assert snapshot["tax_amount"] == 36
    assert snapshot["line_total"] == 236


def test_item_rejects_inconsistent_tax_totals() -> None:
    item = SalesOrderItemCreateRequest(
        description="Producto externo",
        quantity=1,
        unit_value=100,
        unit_price=118,
        subtotal=100,
        tax_amount=18,
        line_total=150,
    )

    with pytest.raises(ValueError, match="subtotal más impuestos"):
        _snapshot_item(item.model_dump())
