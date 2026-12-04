"""Decimal-only calculation for Catálogo 09 credit-note adjustments.

All monetary values enter as strings/decimals and leave quantized to cents with
``ROUND_HALF_UP``.  Global adjustments are distributed with the largest
remainder method so the sum of the adjusted lines always equals the document
effect exactly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP

from .catalog import (
    MECHANISM_DESCRIPTIVE,
    MECHANISM_FULL_RETURN,
    MECHANISM_FULL_REVERSAL,
    MECHANISM_GLOBAL_AMOUNT,
    MECHANISM_LINE_AMOUNT,
    MECHANISM_PARTIAL_RETURN,
    MECHANISM_PAYMENT_TERMS,
    MECHANISM_VALUE_DECREASE,
    ReasonRule,
)

ZERO = Decimal("0")
CENT = Decimal("0.01")
QUANTITY_STEP = Decimal("0.0001")
TAXED_AFFECTATION_CODES = frozenset({"10", "11", "12", "13", "14", "15", "16", "17"})


class AdjustmentConflict(ValueError):
    """A syntactically valid request would over-adjust the document."""


@dataclass(frozen=True)
class OriginalItem:
    id: str
    line_number: int
    description: str
    quantity: Decimal
    unit_value: Decimal
    subtotal: Decimal
    igv: Decimal
    total: Decimal
    tax_rate: Decimal
    tax_affectation_code: str = "10"
    discount: Decimal = ZERO


@dataclass(frozen=True)
class LineState:
    item: OriginalItem
    reserved_amount: Decimal = ZERO
    reserved_taxable: Decimal = ZERO
    reserved_igv: Decimal = ZERO
    reserved_quantity: Decimal = ZERO

    @property
    def remaining_amount(self) -> Decimal:
        return max(self.item.total - self.reserved_amount, ZERO)

    @property
    def remaining_taxable(self) -> Decimal:
        return max(self.item.subtotal - self.reserved_taxable, ZERO)

    @property
    def remaining_igv(self) -> Decimal:
        return max(self.item.igv - self.reserved_igv, ZERO)

    @property
    def remaining_quantity(self) -> Decimal:
        return max(self.item.quantity - self.reserved_quantity, ZERO)


@dataclass(frozen=True)
class LineEffect:
    source_item_id: str
    line_number: int
    description: str
    quantity: Decimal
    unit_value: Decimal
    taxable: Decimal
    igv: Decimal
    total: Decimal
    tax_rate: Decimal
    tax_affectation_code: str
    adjustment_kind: str


@dataclass(frozen=True)
class Adjustment:
    mechanism: str
    total: Decimal
    taxable: Decimal
    igv: Decimal
    line_effects: tuple[LineEffect, ...]
    adjustment_json: dict = field(default_factory=dict)


def as_decimal(value: object, field_name: str = "importe") -> Decimal:
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} debe ser numérico")
    else:
        try:
            parsed = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"{field_name} debe ser numérico") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} debe ser finito")
    return parsed


def money(value: object, field_name: str = "importe") -> Decimal:
    return as_decimal(value, field_name).quantize(CENT, rounding=ROUND_HALF_UP)


def quantity(value: object) -> Decimal:
    return as_decimal(value, "cantidad").quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP)


def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Distribute ``total`` proportionally using largest remainder.

    The returned cents always add up to ``total`` exactly.  Ties are resolved by
    the original line order, which keeps the backfill and every future note
    deterministic.
    """
    if not weights:
        raise ValueError("No hay líneas para distribuir el ajuste")
    if any(weight < 0 for weight in weights):
        raise ValueError("Los pesos de distribución no pueden ser negativos")
    total = money(total)
    weight_sum = sum(weights, ZERO)
    if weight_sum <= 0:
        weights = [Decimal("1") for _ in weights]
        weight_sum = Decimal(len(weights))

    total_cents = int((total * 100).to_integral_value(rounding=ROUND_HALF_UP))
    raw = [(Decimal(total_cents) * weight) / weight_sum for weight in weights]
    floors = [int(value.to_integral_value(rounding=ROUND_FLOOR)) for value in raw]
    remainder = total_cents - sum(floors)
    order = sorted(
        range(len(raw)),
        key=lambda index: (raw[index] - floors[index], -index),
        reverse=True,
    )
    for index in order[:remainder]:
        floors[index] += 1
    return [Decimal(cents) / 100 for cents in floors]


def _present(request: dict, key: str) -> bool:
    return key in request and request[key] is not None


def validate_request(rule: ReasonRule, request: dict) -> None:
    """Reject fields that are not part of the selected reason (HTTP 422)."""
    has_amount = _present(request, "amount")
    has_percentage = _present(request, "percentage")
    has_lines = _present(request, "lines")
    has_descriptions = _present(request, "description_corrections")
    has_payment_terms = _present(request, "payment_terms")

    if has_amount and not rule.allows_amount:
        raise ValueError(f"El motivo {rule.code} no admite 'amount'")
    if has_percentage and not rule.allows_percentage:
        raise ValueError(f"El motivo {rule.code} no admite 'percentage'")
    if has_lines and not rule.allows_lines:
        raise ValueError(f"El motivo {rule.code} no admite 'lines'")
    if has_descriptions and not rule.allows_descriptions:
        raise ValueError(f"El motivo {rule.code} no admite 'description_corrections'")
    if has_payment_terms and not rule.allows_payment_terms:
        raise ValueError(f"El motivo {rule.code} no admite 'payment_terms'")

    mechanism = rule.mechanism
    if mechanism == MECHANISM_GLOBAL_AMOUNT:
        if has_amount == has_percentage:
            raise ValueError("El motivo 04 exige exactamente uno de 'amount' o 'percentage'")
        if has_amount and money(request["amount"], "amount") <= 0:
            raise ValueError("El importe del ajuste debe ser mayor que cero")
        if has_percentage:
            percent = as_decimal(request["percentage"], "percentage")
            if percent <= 0 or percent > 100:
                raise ValueError("El porcentaje debe estar entre 0 y 100")
    elif mechanism == MECHANISM_VALUE_DECREASE:
        if not has_amount:
            raise ValueError("El motivo 09 exige 'amount'")
        if money(request["amount"], "amount") <= 0:
            raise ValueError("El importe del ajuste debe ser mayor que cero")
    elif mechanism == MECHANISM_LINE_AMOUNT:
        if not has_lines or not isinstance(request["lines"], list) or not request["lines"]:
            raise ValueError("El motivo 05 exige al menos una línea con 'amount'")
        for index, line in enumerate(request["lines"]):
            if not isinstance(line, dict) or not line.get("source_item_id"):
                raise ValueError(f"lines[{index}].source_item_id es obligatorio")
            if not _present(line, "amount") or money(line["amount"], f"lines[{index}].amount") <= 0:
                raise ValueError(f"lines[{index}].amount debe ser mayor que cero")
            if _present(line, "quantity"):
                raise ValueError(f"lines[{index}] del motivo 05 no admite 'quantity'")
    elif mechanism in (MECHANISM_FULL_RETURN, MECHANISM_PARTIAL_RETURN):
        if not has_lines or not isinstance(request["lines"], list) or not request["lines"]:
            raise ValueError(f"El motivo {rule.code} exige al menos una línea")
        for index, line in enumerate(request["lines"]):
            if not isinstance(line, dict) or not line.get("source_item_id"):
                raise ValueError(f"lines[{index}].source_item_id es obligatorio")
            if not _present(line, "quantity") or quantity(line["quantity"]) <= 0:
                raise ValueError(f"lines[{index}].quantity debe ser mayor que cero")
            if _present(line, "amount"):
                raise ValueError(f"lines[{index}] del motivo {rule.code} no admite 'amount'")
    elif mechanism == MECHANISM_DESCRIPTIVE:
        if not has_descriptions or not isinstance(request["description_corrections"], list) or not request["description_corrections"]:
            raise ValueError("El motivo 03 exige al menos una corrección descriptiva")
        seen: set[str] = set()
        for index, correction in enumerate(request["description_corrections"]):
            if not isinstance(correction, dict) or not correction.get("source_item_id"):
                raise ValueError(f"description_corrections[{index}].source_item_id es obligatorio")
            source = str(correction["source_item_id"])
            if source in seen:
                raise ValueError("No se puede corregir dos veces la misma línea")
            seen.add(source)
            text = correction.get("description")
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"description_corrections[{index}].description es obligatorio")
    elif mechanism == MECHANISM_PAYMENT_TERMS:
        terms = request.get("payment_terms")
        if not isinstance(terms, dict) or not isinstance(terms.get("installments"), list) or not terms["installments"]:
            raise ValueError("El motivo 13 exige 'payment_terms.installments'")
        for index, installment in enumerate(terms["installments"]):
            if not isinstance(installment, dict):
                raise ValueError(f"payment_terms.installments[{index}] debe ser un objeto")
            if money(installment.get("amount"), f"installments[{index}].amount") <= 0:
                raise ValueError(f"payment_terms.installments[{index}].amount debe ser mayor que cero")
            try:
                date.fromisoformat(str(installment.get("due_date")))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"payment_terms.installments[{index}].due_date debe usar YYYY-MM-DD"
                ) from exc


def _state_by_source(lines: list[LineState]) -> dict[str, LineState]:
    return {line.item.id: line for line in lines}


def _effect_from_gross(
    state: LineState,
    *,
    gross: Decimal,
    adjustment_kind: str,
    quantity_value: Decimal = ZERO,
    description: str | None = None,
) -> LineEffect:
    gross = money(gross)
    remaining = state.remaining_amount
    if remaining <= 0:
        taxable = ZERO
    elif state.remaining_igv <= 0 or state.item.tax_affectation_code not in TAXED_AFFECTATION_CODES:
        taxable = gross
    else:
        taxable = money(gross * state.remaining_taxable / remaining)
    taxable = min(taxable, state.remaining_taxable)
    igv = min(gross - taxable, state.remaining_igv)
    total = taxable + igv
    unit = ZERO if quantity_value <= 0 else (taxable / quantity_value).quantize(
        Decimal("0.00000001"), rounding=ROUND_HALF_UP
    )
    return LineEffect(
        source_item_id=state.item.id,
        line_number=state.item.line_number,
        description=description or state.item.description,
        quantity=quantity_value,
        unit_value=unit,
        taxable=money(taxable),
        igv=money(igv),
        total=money(total),
        tax_rate=state.item.tax_rate,
        tax_affectation_code=state.item.tax_affectation_code,
        adjustment_kind=adjustment_kind,
    )


def _full_reversal(lines: list[LineState]) -> Adjustment:
    remaining_total = sum((line.remaining_amount for line in lines), ZERO)
    if money(remaining_total) <= 0:
        raise AdjustmentConflict("El comprobante ya no tiene saldo ajustable")
    effects: list[LineEffect] = []
    # Allocate taxable and IGV independently so the note totals are exact even
    # when previous partial adjustments changed the line composition.
    taxable_parts = allocate(
        money(sum((line.remaining_taxable for line in lines), ZERO)),
        [line.remaining_taxable for line in lines],
    )
    igv_parts = allocate(
        money(sum((line.remaining_igv for line in lines), ZERO)),
        [line.remaining_igv for line in lines],
    )
    for state, taxable, igv in zip(lines, taxable_parts, igv_parts, strict=True):
        total = taxable + igv
        if total <= 0 and state.remaining_quantity <= 0:
            continue
        unit = ZERO
        if state.remaining_quantity > 0:
            unit = (taxable / state.remaining_quantity).quantize(
                Decimal("0.00000001"), rounding=ROUND_HALF_UP
            )
        effects.append(
            LineEffect(
                source_item_id=state.item.id,
                line_number=state.item.line_number,
                description=state.item.description,
                quantity=state.remaining_quantity,
                unit_value=unit,
                taxable=money(taxable),
                igv=money(igv),
                total=money(total),
                tax_rate=state.item.tax_rate,
                tax_affectation_code=state.item.tax_affectation_code,
                adjustment_kind="FULL_REVERSAL",
            )
        )
    return Adjustment(
        mechanism=MECHANISM_FULL_REVERSAL,
        total=money(sum((effect.total for effect in effects), ZERO)),
        taxable=money(sum((effect.taxable for effect in effects), ZERO)),
        igv=money(sum((effect.igv for effect in effects), ZERO)),
        line_effects=tuple(effects),
    )


def _global_adjustment(rule: ReasonRule, request: dict, lines: list[LineState]) -> Adjustment:
    remaining_total = money(sum((line.remaining_amount for line in lines), ZERO))
    if remaining_total <= 0:
        raise AdjustmentConflict("El comprobante ya no tiene saldo ajustable")

    effects: list[LineEffect] = []
    if _present(request, "percentage"):
        percent = as_decimal(request["percentage"], "percentage")
        for state in lines:
            taxable = money(state.remaining_taxable * percent / Decimal("100"))
            if state.item.tax_affectation_code in TAXED_AFFECTATION_CODES:
                igv = money(taxable * state.item.tax_rate / Decimal("100"))
            else:
                igv = ZERO
            igv = min(igv, state.remaining_igv)
            total = taxable + igv
            if total <= 0:
                continue
            effects.append(
                _effect_from_gross(
                    state,
                    gross=total,
                    adjustment_kind=rule.mechanism,
                    quantity_value=ZERO,
                )
            )
    else:
        gross = money(request["amount"], "amount")
        if gross > remaining_total:
            raise AdjustmentConflict("El ajuste excede el saldo monetario del comprobante")
        parts = allocate(gross, [line.remaining_amount for line in lines])
        for state, part in zip(lines, parts, strict=True):
            if part <= 0:
                continue
            effects.append(
                _effect_from_gross(
                    state,
                    gross=part,
                    adjustment_kind=rule.mechanism,
                    quantity_value=ZERO,
                )
            )

    total = money(sum((effect.total for effect in effects), ZERO))
    if total <= 0:
        raise AdjustmentConflict("El ajuste no genera efecto monetario")
    if total > remaining_total:
        raise AdjustmentConflict("El ajuste excede el saldo monetario del comprobante")
    return Adjustment(
        mechanism=rule.mechanism,
        total=total,
        taxable=money(sum((effect.taxable for effect in effects), ZERO)),
        igv=money(sum((effect.igv for effect in effects), ZERO)),
        line_effects=tuple(effects),
        adjustment_json={"amount": str(total)},
    )


def _line_adjustment(request: dict, lines: list[LineState]) -> Adjustment:
    by_source = _state_by_source(lines)
    effects: list[LineEffect] = []
    seen: set[str] = set()
    for line in request["lines"]:
        source = str(line["source_item_id"])
        if source in seen:
            raise ValueError("Una línea no puede ajustarse dos veces en la misma nota")
        seen.add(source)
        state = by_source.get(source)
        if state is None:
            raise ValueError("La línea ajustada no pertenece al comprobante afectado")
        amount = money(line["amount"], "lines[].amount")
        if amount > state.remaining_amount:
            raise AdjustmentConflict("El descuento por línea excede su saldo monetario")
        effects.append(
            _effect_from_gross(
                state,
                gross=amount,
                adjustment_kind=MECHANISM_LINE_AMOUNT,
                quantity_value=ZERO,
            )
        )
    total = money(sum((effect.total for effect in effects), ZERO))
    return Adjustment(
        mechanism=MECHANISM_LINE_AMOUNT,
        total=total,
        taxable=money(sum((effect.taxable for effect in effects), ZERO)),
        igv=money(sum((effect.igv for effect in effects), ZERO)),
        line_effects=tuple(effects),
        adjustment_json={"lines": request["lines"]},
    )


def _return_adjustment(rule: ReasonRule, request: dict, lines: list[LineState]) -> Adjustment:
    by_source = _state_by_source(lines)
    provided: dict[str, dict] = {}
    for line in request["lines"]:
        source = str(line["source_item_id"])
        if source in provided:
            raise ValueError("Una línea no puede devolverse dos veces en la misma nota")
        if source not in by_source:
            raise ValueError("La línea devuelta no pertenece al comprobante afectado")
        provided[source] = line

    is_full = rule.mechanism == MECHANISM_FULL_RETURN
    if is_full:
        expected = {line.item.id for line in lines if line.remaining_quantity > 0}
        if set(provided) != expected:
            raise ValueError("La devolución total exige todas las líneas con cantidad pendiente")

    effects: list[LineEffect] = []
    for state in lines:
        if state.item.id not in provided:
            continue
        requested_quantity = quantity(provided[state.item.id]["quantity"])
        if requested_quantity <= 0:
            raise ValueError("La cantidad devuelta debe ser mayor que cero")
        if requested_quantity > state.remaining_quantity:
            raise AdjustmentConflict("La cantidad devuelta excede el saldo de la línea")
        if is_full:
            requested_quantity = state.remaining_quantity
            taxable, igv = state.remaining_taxable, state.remaining_igv
        else:
            per_unit_taxable = state.item.subtotal / state.item.quantity
            per_unit_igv = state.item.igv / state.item.quantity
            taxable = money(per_unit_taxable * requested_quantity)
            igv = money(per_unit_igv * requested_quantity)
            if taxable > state.remaining_taxable or igv > state.remaining_igv:
                raise AdjustmentConflict("El valor devuelto excede el saldo de la línea")
        total = taxable + igv
        if total <= 0:
            raise AdjustmentConflict("La devolución no genera efecto monetario")
        unit = (taxable / requested_quantity).quantize(
            Decimal("0.00000001"), rounding=ROUND_HALF_UP
        )
        effects.append(
            LineEffect(
                source_item_id=state.item.id,
                line_number=state.item.line_number,
                description=state.item.description,
                quantity=requested_quantity,
                unit_value=unit,
                taxable=money(taxable),
                igv=money(igv),
                total=money(total),
                tax_rate=state.item.tax_rate,
                tax_affectation_code=state.item.tax_affectation_code,
                adjustment_kind=rule.mechanism,
            )
        )
    total = money(sum((effect.total for effect in effects), ZERO))
    if total <= 0:
        raise AdjustmentConflict("La devolución no genera efecto monetario")
    return Adjustment(
        mechanism=rule.mechanism,
        total=total,
        taxable=money(sum((effect.taxable for effect in effects), ZERO)),
        igv=money(sum((effect.igv for effect in effects), ZERO)),
        line_effects=tuple(effects),
        adjustment_json={"lines": request["lines"]},
    )


def _descriptive_adjustment(request: dict, lines: list[LineState]) -> Adjustment:
    by_source = _state_by_source(lines)
    effects: list[LineEffect] = []
    for correction in request["description_corrections"]:
        source = str(correction["source_item_id"])
        state = by_source.get(source)
        if state is None:
            raise ValueError("La línea corregida no pertenece al comprobante afectado")
        effects.append(
            LineEffect(
                source_item_id=state.item.id,
                line_number=state.item.line_number,
                description=str(correction["description"]).strip(),
                quantity=ZERO,
                unit_value=ZERO,
                taxable=ZERO,
                igv=ZERO,
                total=ZERO,
                tax_rate=state.item.tax_rate,
                tax_affectation_code=state.item.tax_affectation_code,
                adjustment_kind=MECHANISM_DESCRIPTIVE,
            )
        )
    return Adjustment(
        mechanism=MECHANISM_DESCRIPTIVE,
        total=ZERO,
        taxable=ZERO,
        igv=ZERO,
        line_effects=tuple(effects),
        adjustment_json={"description_corrections": request["description_corrections"]},
    )


def _payment_terms_adjustment(request: dict, lines: list[LineState], original_total: Decimal) -> Adjustment:
    installments = request["payment_terms"]["installments"]
    schedule_total = money(sum((money(row["amount"]) for row in installments), ZERO))
    if abs(schedule_total - money(original_total)) > CENT:
        raise ValueError(
            "La suma de cuotas debe coincidir con el total del comprobante original"
        )
    effects = tuple(
        LineEffect(
            source_item_id=state.item.id,
            line_number=state.item.line_number,
            description=state.item.description,
            quantity=ZERO,
            unit_value=ZERO,
            taxable=ZERO,
            igv=ZERO,
            total=ZERO,
            tax_rate=state.item.tax_rate,
            tax_affectation_code=state.item.tax_affectation_code,
            adjustment_kind=MECHANISM_PAYMENT_TERMS,
        )
        for state in lines
    )
    return Adjustment(
        mechanism=MECHANISM_PAYMENT_TERMS,
        total=ZERO,
        taxable=ZERO,
        igv=ZERO,
        line_effects=effects,
        adjustment_json={"payment_terms": request["payment_terms"]},
    )


def calculate_adjustment(
    *,
    rule: ReasonRule,
    request: dict,
    lines: list[LineState],
    original_total: Decimal | None = None,
) -> Adjustment:
    validate_request(rule, request)
    if not lines:
        raise ValueError("El comprobante afectado no tiene líneas fiscales")

    if rule.mechanism == MECHANISM_FULL_REVERSAL:
        return _full_reversal(lines)
    if rule.mechanism in (MECHANISM_GLOBAL_AMOUNT, MECHANISM_VALUE_DECREASE):
        return _global_adjustment(rule, request, lines)
    if rule.mechanism == MECHANISM_LINE_AMOUNT:
        return _line_adjustment(request, lines)
    if rule.mechanism in (MECHANISM_FULL_RETURN, MECHANISM_PARTIAL_RETURN):
        return _return_adjustment(rule, request, lines)
    if rule.mechanism == MECHANISM_DESCRIPTIVE:
        return _descriptive_adjustment(request, lines)
    if rule.mechanism == MECHANISM_PAYMENT_TERMS:
        return _payment_terms_adjustment(request, lines, original_total or ZERO)
    raise ValueError(f"Mecanismo de ajuste no soportado: {rule.mechanism}")


def has_credit_terms(snapshot: dict) -> bool:
    """Return whether the affected invoice models credit installments."""
    terms = snapshot.get("payment_terms") or snapshot.get("paymentTerms") or snapshot.get("forma_pago")
    if isinstance(terms, dict):
        installments = terms.get("installments") or terms.get("cuotas")
        mode = str(terms.get("mode") or terms.get("tipo") or "").upper()
        if isinstance(installments, list) and installments and mode in ("", "CREDITO", "CRÉDITO", "CREDIT"):
            return True
    cuotas = snapshot.get("cuotas")
    return isinstance(cuotas, list) and bool(cuotas)


def credit_terms(snapshot: dict) -> list[dict]:
    terms = snapshot.get("payment_terms") or snapshot.get("paymentTerms") or {}
    installments = terms.get("installments") or terms.get("cuotas") or snapshot.get("cuotas") or []
    return installments if isinstance(installments, list) else []
