from decimal import Decimal

import pytest

from plugins.ventas.facturacion.backend.credit_notes import calculation
from plugins.ventas.facturacion.backend.credit_notes.catalog import reason_rule


def line() -> calculation.LineState:
    return calculation.LineState(
        item=calculation.OriginalItem(
            id="item-1",
            line_number=1,
            description="Linea",
            quantity=Decimal("1"),
            unit_value=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            igv=Decimal("18.00"),
            total=Decimal("118.00"),
            tax_rate=Decimal("18.00"),
            tax_affectation_code="10",
        )
    )


@pytest.mark.parametrize(
    ("code", "field"),
    [
        ("01", "amount"),
        ("01", "lines"),
        ("03", "amount"),
        ("04", "lines"),
        ("05", "percentage"),
        ("06", "amount"),
        ("07", "amount"),
        ("09", "lines"),
        ("13", "amount"),
    ],
)
def test_rejects_fields_not_applicable_to_reason(code, field):
    request = {"reason_code": code, "reason": "SUSTENTO", field: "1"}
    with pytest.raises(ValueError, match="no admite"):
        calculation.validate_request(reason_rule(code), request)


def test_reason_04_requires_exactly_one_of_amount_or_percentage():
    rule = reason_rule("04")
    with pytest.raises(ValueError, match="exactamente uno"):
        calculation.validate_request(rule, {"reason_code": "04", "reason": "DCTO"})
    with pytest.raises(ValueError, match="exactamente uno"):
        calculation.validate_request(
            rule,
            {"reason_code": "04", "reason": "DCTO", "amount": "1", "percentage": "1"},
        )
    calculation.validate_request(rule, {"reason_code": "04", "reason": "DCTO", "amount": "1"})
    calculation.validate_request(rule, {"reason_code": "04", "reason": "DCTO", "percentage": "1"})


def test_reason_03_requires_a_description_correction():
    with pytest.raises(ValueError, match="corrección descriptiva"):
        calculation.validate_request(reason_rule("03"), {"reason_code": "03", "reason": "TEXTO"})


def test_reason_05_requires_amount_per_line_and_no_quantity():
    rule = reason_rule("05")
    with pytest.raises(ValueError, match="amount"):
        calculation.validate_request(
            rule,
            {"reason_code": "05", "reason": "DCTO", "lines": [{"source_item_id": "item-1"}]},
        )
    with pytest.raises(ValueError, match="no admite 'quantity'"):
        calculation.validate_request(
            rule,
            {
                "reason_code": "05",
                "reason": "DCTO",
                "lines": [{"source_item_id": "item-1", "amount": "1", "quantity": "1"}],
            },
        )


def test_reason_06_and_07_require_quantities_not_amounts():
    for code in ("06", "07"):
        rule = reason_rule(code)
        with pytest.raises(ValueError, match="quantity"):
            calculation.validate_request(
                rule,
                {"reason_code": code, "reason": "DEV", "lines": [{"source_item_id": "item-1", "amount": "1"}]},
            )
        with pytest.raises(ValueError, match="no admite 'amount'"):
            calculation.validate_request(
                rule,
                {
                    "reason_code": code,
                    "reason": "DEV",
                    "lines": [{"source_item_id": "item-1", "quantity": "1", "amount": "1"}],
                },
            )


def test_reason_13_requires_valid_installments():
    rule = reason_rule("13")
    with pytest.raises(ValueError, match="installments"):
        calculation.validate_request(rule, {"reason_code": "13", "reason": "CUOTAS"})
    with pytest.raises(ValueError, match="due_date"):
        calculation.validate_request(
            rule,
            {
                "reason_code": "13",
                "reason": "CUOTAS",
                "payment_terms": {"installments": [{"number": 1, "amount": "10", "due_date": "15/01/2027"}]},
            },
        )


def test_reason_13_rejects_schedule_that_changes_invoice_total():
    with pytest.raises(ValueError, match="suma de cuotas"):
        calculation.calculate_adjustment(
            rule=reason_rule("13"),
            request={
                "reason_code": "13",
                "reason": "CUOTAS",
                "payment_terms": {"installments": [{"number": 1, "amount": "99", "due_date": "2027-01-15"}]},
            },
            lines=[line()],
            original_total=Decimal("118.00"),
        )


def test_reason_06_requires_all_remaining_lines():
    second = calculation.LineState(
        item=calculation.OriginalItem(
            id="item-2",
            line_number=2,
            description="Linea 2",
            quantity=Decimal("1"),
            unit_value=Decimal("10"),
            subtotal=Decimal("10"),
            igv=Decimal("1.80"),
            total=Decimal("11.80"),
            tax_rate=Decimal("18"),
            tax_affectation_code="10",
        )
    )
    with pytest.raises(ValueError, match="todas las líneas"):
        calculation.calculate_adjustment(
            rule=reason_rule("06"),
            request={"reason_code": "06", "reason": "DEV", "lines": [{"source_item_id": "item-1", "quantity": "1"}]},
            lines=[line(), second],
        )
