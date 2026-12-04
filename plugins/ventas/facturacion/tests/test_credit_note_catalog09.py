from decimal import Decimal

import pytest

from plugins.ventas.facturacion.backend.credit_notes import calculation
from plugins.ventas.facturacion.backend.credit_notes.catalog import (
    CATALOG_09,
    IMPLEMENTED_REASON_CODES,
    MECHANISM_FULL_REVERSAL,
    MECHANISM_PAYMENT_TERMS,
    reason_rule,
)


def item(line=1, *, quantity="2", subtotal="100.00", igv="18.00", total="118.00", tax_rate="18.00"):
    return calculation.OriginalItem(
        id=f"item-{line}",
        line_number=line,
        description=f"Linea {line}",
        quantity=Decimal(quantity),
        unit_value=Decimal(subtotal) / Decimal(quantity),
        subtotal=Decimal(subtotal),
        igv=Decimal(igv),
        total=Decimal(total),
        tax_rate=Decimal(tax_rate),
        tax_affectation_code="10",
    )


def state(**kwargs) -> calculation.LineState:
    return calculation.LineState(item=item(**kwargs))


def test_catalog_version_and_implemented_codes():
    assert IMPLEMENTED_REASON_CODES == ("01", "02", "03", "04", "05", "06", "07", "09", "13")
    assert reason_rule("01").mechanism == MECHANISM_FULL_REVERSAL
    assert reason_rule("13").mechanism == MECHANISM_PAYMENT_TERMS
    assert "08" not in CATALOG_09 and "10" not in CATALOG_09


def test_reason_rule_rejects_unimplemented_code():
    with pytest.raises(ValueError, match="no habilitado"):
        reason_rule("08")


def test_catalog_09_percentage_uses_decimal_and_sales_value():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("04"),
        request={"reason_code": "04", "reason": "DESCUENTO", "percentage": "5"},
        lines=[state()],
    )
    assert adjustment.total == Decimal("5.90")
    assert adjustment.taxable == Decimal("5.00")
    assert adjustment.igv == Decimal("0.90")
    assert adjustment.line_effects[0].source_item_id == "item-1"


def test_catalog_09_amount_is_total_with_igv_and_allocates_exactly():
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("09"),
        request={"reason_code": "09", "reason": "DISMINUCION", "amount": "10.00"},
        lines=[state(line=1), state(line=2), state(line=3)],
    )
    assert adjustment.total == Decimal("10.00")
    assert sum(effect.total for effect in adjustment.line_effects) == Decimal("10.00")
    assert adjustment.taxable + adjustment.igv == Decimal("10.00")


def test_full_reversal_consumes_remaining_amount_and_quantity():
    lines = [state(), state(line=2)]
    lines[0] = calculation.LineState(
        item=lines[0].item,
        reserved_amount=Decimal("20.00"),
        reserved_taxable=Decimal("16.95"),
        reserved_igv=Decimal("3.05"),
        reserved_quantity=Decimal("0.5"),
    )
    adjustment = calculation.calculate_adjustment(
        rule=reason_rule("01"),
        request={"reason_code": "01", "reason": "ANULACION"},
        lines=lines,
    )
    assert adjustment.total == Decimal("216.00")
    assert adjustment.line_effects[0].quantity == Decimal("1.5000")
    assert adjustment.line_effects[1].quantity == Decimal("2.0000")


def test_line_discount_and_partial_return():
    line = state()
    discount = calculation.calculate_adjustment(
        rule=reason_rule("05"),
        request={"reason_code": "05", "reason": "DESCUENTO ITEM", "lines": [{"source_item_id": "item-1", "amount": "11.80"}]},
        lines=[line],
    )
    assert discount.total == Decimal("11.80")
    assert discount.taxable == Decimal("10.00")
    assert discount.igv == Decimal("1.80")

    returned = calculation.calculate_adjustment(
        rule=reason_rule("07"),
        request={"reason_code": "07", "reason": "DEVOLUCION", "lines": [{"source_item_id": "item-1", "quantity": "0.5"}]},
        lines=[line],
    )
    assert returned.total == Decimal("29.50")
    assert returned.line_effects[0].quantity == Decimal("0.5000")


def test_descriptive_and_payment_terms_have_zero_monetary_effect():
    descriptive = calculation.calculate_adjustment(
        rule=reason_rule("03"),
        request={
            "reason_code": "03",
            "reason": "CORRECCION",
            "description_corrections": [{"source_item_id": "item-1", "description": "Nueva descripcion"}],
        },
        lines=[state()],
    )
    assert descriptive.total == descriptive.taxable == descriptive.igv == Decimal("0")
    assert descriptive.line_effects[0].description == "Nueva descripcion"

    terms = calculation.calculate_adjustment(
        rule=reason_rule("13"),
        request={
            "reason_code": "13",
            "reason": "CUOTAS",
            "payment_terms": {"installments": [{"number": 1, "amount": "118.00", "due_date": "2027-01-15"}]},
        },
        lines=[state()],
        original_total=Decimal("118.00"),
    )
    assert terms.total == Decimal("0")
    assert terms.adjustment_json["payment_terms"]["installments"][0]["amount"] == "118.00"
