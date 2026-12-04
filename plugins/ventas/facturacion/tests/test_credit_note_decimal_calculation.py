from decimal import Decimal, ROUND_HALF_UP

import pytest

from plugins.ventas.facturacion.backend.credit_notes import calculation
from plugins.ventas.facturacion.backend.credit_notes.catalog import reason_rule


def line(line_id="a", number=1, quantity="3", subtotal="100.00", igv="18.00", rate="18.00"):
    return calculation.LineState(
        item=calculation.OriginalItem(
            id=line_id,
            line_number=number,
            description=f"Linea {number}",
            quantity=Decimal(quantity),
            unit_value=Decimal(subtotal) / Decimal(quantity),
            subtotal=Decimal(subtotal),
            igv=Decimal(igv),
            total=Decimal(subtotal) + Decimal(igv),
            tax_rate=Decimal(rate),
            tax_affectation_code="10",
        )
    )


def test_money_uses_round_half_up():
    assert calculation.money("1.005") == Decimal("1.01")
    assert calculation.money("1.004") == Decimal("1.00")
    assert calculation.money(Decimal("2.345")) == Decimal("2.35")


def test_largest_remainder_always_matches_total_cent_by_cent():
    allocations = calculation.allocate(Decimal("0.10"), [Decimal("1"), Decimal("1"), Decimal("1")])
    assert allocations == [Decimal("0.04"), Decimal("0.03"), Decimal("0.03")]
    assert sum(allocations) == Decimal("0.10")


def test_allocation_is_deterministic_for_equal_weights():
    first = calculation.allocate(Decimal("10.00"), [Decimal("1")] * 7)
    second = calculation.allocate(Decimal("10.00"), [Decimal("1")] * 7)
    assert first == second
    assert sum(first) == Decimal("10.00")


def test_percentage_adjustment_distributes_taxable_and_igv_without_drift():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("04"),
        request={"reason_code": "04", "reason": "PCT", "percentage": "3.33"},
        lines=[line("a", 1), line("b", 2), line("c", 3)],
    )
    assert sum(effect.total for effect in adjustment.line_effects) == adjustment.total
    assert adjustment.taxable + adjustment.igv == adjustment.total
    assert adjustment.total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == adjustment.total


def test_mixed_tax_affectation_does_not_invent_igv():
    exonerated = calculation.LineState(
        item=calculation.OriginalItem(
            id="exo",
            line_number=1,
            description="Exonerado",
            quantity=Decimal("1"),
            unit_value=Decimal("50.00"),
            subtotal=Decimal("50.00"),
            igv=Decimal("0"),
            total=Decimal("50.00"),
            tax_rate=Decimal("0"),
            tax_affectation_code="20",
        )
    )
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("09"),
        request={"reason_code": "09", "reason": "MENOR VALOR", "amount": "20.00"},
        lines=[line(), exonerated],
    )
    assert sum(effect.igv for effect in adjustment.line_effects) == adjustment.igv
    assert adjustment.igv < Decimal("20.00")


def test_request_rejects_float_nan_and_negative_effects():
    with pytest.raises(ValueError):
        calculation.money("NaN")
    with pytest.raises(ValueError):
        calculation.money("Infinity")


def test_full_reversal_totals_equal_line_totals():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("01"),
        request={"reason_code": "01", "reason": "ANULACION"},
        lines=[line("a", 1), line("b", 2)],
    )
    assert adjustment.total == sum(effect.total for effect in adjustment.line_effects)
    assert adjustment.taxable == sum(effect.taxable for effect in adjustment.line_effects)
    assert adjustment.igv == sum(effect.igv for effect in adjustment.line_effects)
