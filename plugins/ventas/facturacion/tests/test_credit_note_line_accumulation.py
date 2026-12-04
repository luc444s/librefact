from decimal import Decimal

import pytest

from plugins.ventas.facturacion.backend.credit_notes import calculation
from plugins.ventas.facturacion.backend.credit_notes.catalog import reason_rule


def line(reserved_quantity="0", reserved_amount="0", reserved_taxable="0", reserved_igv="0"):
    return calculation.LineState(
        item=calculation.OriginalItem(
            id="item-1",
            line_number=1,
            description="Linea",
            quantity=Decimal("2"),
            unit_value=Decimal("50.00"),
            subtotal=Decimal("100.00"),
            igv=Decimal("18.00"),
            total=Decimal("118.00"),
            tax_rate=Decimal("18.00"),
            tax_affectation_code="10",
        ),
        reserved_quantity=Decimal(reserved_quantity),
        reserved_amount=Decimal(reserved_amount),
        reserved_taxable=Decimal(reserved_taxable),
        reserved_igv=Decimal(reserved_igv),
    )


def test_accumulated_quantity_never_exceeds_original():
    state = line(reserved_quantity="1.5")
    assert state.remaining_quantity == Decimal("0.5")
    with pytest.raises(calculation.AdjustmentConflict):
        calculation.calculate_adjustment(
            rule=reason_rule("07"),
            request={"reason_code": "07", "reason": "DEV", "lines": [{"source_item_id": "item-1", "quantity": "1"}]},
            lines=[state],
        )


def test_accumulated_amount_never_exceeds_line_balance():
    state = line(reserved_amount="100.00", reserved_taxable="84.75", reserved_igv="15.25")
    assert state.remaining_amount == Decimal("18.00")
    with pytest.raises(calculation.AdjustmentConflict):
        calculation.calculate_adjustment(
            rule=reason_rule("05"),
            request={"reason_code": "05", "reason": "DCTO", "lines": [{"source_item_id": "item-1", "amount": "19.00"}]},
            lines=[state],
        )


def test_global_adjustment_cannot_exceed_document_balance():
    state = line(reserved_amount="110.00", reserved_taxable="93.22", reserved_igv="16.78")
    with pytest.raises(calculation.AdjustmentConflict):
        calculation.calculate_adjustment(
            rule=reason_rule("09"),
            request={"reason_code": "09", "reason": "MENOR", "amount": "9.00"},
            lines=[state],
        )


def test_pending_and_unknown_notes_reserve_until_reconciliation():
    from plugins.ventas.facturacion.backend.credit_notes import service

    for status in ("PENDING", "UNKNOWN", "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"):
        assert status in service.RESERVED_TAX_STATUSES
    assert "REJECTED" not in service.RESERVED_TAX_STATUSES


def test_monetary_discount_does_not_consume_return_quantity():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("09"),
        request={"reason_code": "09", "reason": "MENOR", "amount": "10.00"},
        lines=[line()],
    )
    assert adjustment.total == Decimal("10.00")
    assert all(effect.quantity == Decimal("0") for effect in adjustment.line_effects)


def test_non_monetary_reason_does_not_reserve():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("03"),
        request={
            "reason_code": "03",
            "reason": "TEXTO",
            "description_corrections": [{"source_item_id": "item-1", "description": "Corregida"}],
        },
        lines=[line()],
    )
    assert adjustment.total == Decimal("0")
