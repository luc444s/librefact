"""Versioned Catálogo SUNAT 09 subset implemented by Librefact.

The catalog is intentionally declarative: every reason maps to exactly one
adjustment mechanism.  Request validation and monetary calculation read this
table instead of hard-coding reason codes in the service.
"""

from __future__ import annotations

from dataclasses import dataclass

CATALOG_VERSION = "09-v1"

MECHANISM_FULL_REVERSAL = "FULL_REVERSAL"
MECHANISM_DESCRIPTIVE = "DESCRIPTIVE"
MECHANISM_GLOBAL_AMOUNT = "GLOBAL_AMOUNT"
MECHANISM_LINE_AMOUNT = "LINE_AMOUNT"
MECHANISM_FULL_RETURN = "FULL_RETURN"
MECHANISM_PARTIAL_RETURN = "PARTIAL_RETURN"
MECHANISM_VALUE_DECREASE = "VALUE_DECREASE"
MECHANISM_PAYMENT_TERMS = "PAYMENT_TERMS"


@dataclass(frozen=True)
class ReasonRule:
    code: str
    label: str
    mechanism: str
    monetary: bool
    requires_amount: bool = False
    requires_percentage: bool = False
    requires_lines: bool = False
    requires_descriptions: bool = False
    requires_payment_terms: bool = False

    @property
    def allows_amount(self) -> bool:
        return self.requires_amount

    @property
    def allows_percentage(self) -> bool:
        return self.requires_percentage

    @property
    def allows_lines(self) -> bool:
        return self.requires_lines

    @property
    def allows_descriptions(self) -> bool:
        return self.requires_descriptions

    @property
    def allows_payment_terms(self) -> bool:
        return self.requires_payment_terms


CATALOG_09: dict[str, ReasonRule] = {
    "01": ReasonRule("01", "Anulación de la operación", MECHANISM_FULL_REVERSAL, True),
    "02": ReasonRule("02", "Anulación por error en el RUC", MECHANISM_FULL_REVERSAL, True),
    "03": ReasonRule(
        "03",
        "Corrección por error en la descripción",
        MECHANISM_DESCRIPTIVE,
        False,
        requires_descriptions=True,
    ),
    "04": ReasonRule(
        "04",
        "Descuento global",
        MECHANISM_GLOBAL_AMOUNT,
        True,
        requires_amount=True,
        requires_percentage=True,
    ),
    "05": ReasonRule(
        "05",
        "Descuento por ítem",
        MECHANISM_LINE_AMOUNT,
        True,
        requires_lines=True,
    ),
    "06": ReasonRule(
        "06",
        "Devolución total",
        MECHANISM_FULL_RETURN,
        True,
        requires_lines=True,
    ),
    "07": ReasonRule(
        "07",
        "Devolución parcial",
        MECHANISM_PARTIAL_RETURN,
        True,
        requires_lines=True,
    ),
    "09": ReasonRule(
        "09",
        "Disminución en el valor",
        MECHANISM_VALUE_DECREASE,
        True,
        requires_amount=True,
    ),
    "13": ReasonRule(
        "13",
        "Ajustes - modificación de las condiciones de pago",
        MECHANISM_PAYMENT_TERMS,
        False,
        requires_payment_terms=True,
    ),
}

IMPLEMENTED_REASON_CODES = tuple(CATALOG_09)


def reason_rule(code: str) -> ReasonRule:
    rule = CATALOG_09.get(str(code))
    if rule is None:
        raise ValueError(f"Motivo de Catálogo 09 no habilitado: {code}")
    return rule


def reason_label(code: str) -> str:
    return reason_rule(code).label
