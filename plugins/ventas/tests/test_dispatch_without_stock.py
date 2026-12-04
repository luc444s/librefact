from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from plugins.ventas.backend.services.orders import dispatch_order


class RecordingSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, value: object) -> None:
        self.added.append(value)

    def flush(self) -> None:
        pass


def make_order(*, status: str = "CONFIRMED", items: list[object] | None = None) -> SimpleNamespace:
    return SimpleNamespace(id="order-1", status=status, items=[] if items is None else items)


def test_dispatch_completes_pending_quantities_without_stock() -> None:
    db = RecordingSession()
    pending = SimpleNamespace(quantity=5, dispatched_qty=2)
    complete = SimpleNamespace(quantity=3, dispatched_qty=3)
    order = make_order(items=[pending, complete])

    result = dispatch_order(db, order=order, user_id="user-1", reason="delivery")

    assert result is order
    assert order.status == "DISPATCHED"
    assert pending.dispatched_qty == 5
    assert complete.dispatched_qty == 3


def test_dispatch_rejects_order_without_items() -> None:
    with pytest.raises(ValueError, match="sin items"):
        dispatch_order(RecordingSession(), order=make_order())


def test_dispatch_rejects_invalid_transition() -> None:
    item = SimpleNamespace(quantity=1, dispatched_qty=0)

    with pytest.raises(ValueError, match="No se puede pasar"):
        dispatch_order(RecordingSession(), order=make_order(status="DRAFT", items=[item]))


def test_router_keeps_dispatch_path_and_permission_dependency() -> None:
    router_path = Path(__file__).parents[1] / "backend" / "routers" / "orders.py"
    tree = ast.parse(router_path.read_text())

    dispatch_function = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "dispatch_order"
    )
    decorator = next(
        node
        for node in dispatch_function.decorator_list
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "post"
    )

    assert ast.literal_eval(decorator.args[0]) == "/{order_id}/dispatch"
    dependencies = next(
        keyword.value for keyword in decorator.keywords if keyword.arg == "dependencies"
    )
    assert isinstance(dependencies, ast.List)
    assert [item.id for item in dependencies.elts if isinstance(item, ast.Name)] == [
        "REQUIRE_ORDER_DISPATCH"
    ]
