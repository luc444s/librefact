from __future__ import annotations

from datetime import date

from plugins.ventas.backend.models import SalesOrder, SalesOrderEvent, SalesOrderItem
from plugins.ventas.backend.services import orders


class RecordingSession:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.flush_count = 0

    def add(self, value: object) -> None:
        if isinstance(value, SalesOrder) and value.id is None:
            value.id = "order-1"
        self.added.append(value)

    def flush(self) -> None:
        self.flush_count += 1


def test_create_order_is_numbered_and_fully_dispatched(monkeypatch) -> None:
    db = RecordingSession()
    series_assignments: list[SalesOrder] = []

    def assign_series(_db: object, *, order: SalesOrder) -> None:
        series_assignments.append(order)
        order.document_series_id = "series-1"
        order.document_series = "NV01"
        order.document_number = 7
        order.document_full_number = "NV01-00000007"

    monkeypatch.setattr(orders, "_assign_document_series", assign_series)

    order = orders.create_order(
        db,  # type: ignore[arg-type]
        tenant_id="tenant-1",
        document_type="NOTA_VENTA",
        customer_id=None,
        customer_name="Cliente",
        customer_document_type=None,
        customer_document_number=None,
        customer_address=None,
        items_payload=[
            {
                "description": "Servicio",
                "quantity": 2,
                "unit_price": 118,
                "tax_rate": 18,
            }
        ],
        expected_date=date(2026, 12, 10),
        notes=None,
        created_by="user-1",
    )

    items = [value for value in db.added if isinstance(value, SalesOrderItem)]
    events = [value for value in db.added if isinstance(value, SalesOrderEvent)]

    assert order.status == "DISPATCHED"
    assert order.document_full_number == "NV01-00000007"
    assert series_assignments == [order]
    assert len(items) == 1
    assert items[0].dispatched_qty == items[0].quantity == 2
    assert len(events) == 1
    assert events[0].order_id == order.id
    assert events[0].from_status is None
    assert events[0].to_status == "DISPATCHED"
    assert events[0].user_id == "user-1"
