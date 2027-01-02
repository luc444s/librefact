"""Shape-only coercions for explicitly opted-in legacy integrations."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .dates import parse_date

_TRUE = {"1", "s", "si", "sí", "true"}
_FALSE = {"", "0", "n", "no", "false"}


def _date(value: object, field: str, error_type: type[ValueError]) -> str:
    try:
        return parse_date(value).strftime("%d-%m-%Y")
    except (TypeError, ValueError) as exc:
        raise error_type(f"{field} debe tener una fecha válida") from exc


def _boolean(value: object, field: str, error_type: type[ValueError]) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    raw = str(value).strip().lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise error_type(f"{field} debe ser booleano")


def _number(value: object, field: str, error_type: type[ValueError]):
    if value in (None, ""):
        return Decimal("0")
    if not isinstance(value, str):
        if isinstance(value, bool):
            raise error_type(f"{field} debe ser numérico")
        try:
            number = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise error_type(f"{field} debe ser numérico") from exc
        if not number.is_finite():
            raise error_type(f"{field} debe ser numérico")
        return number
    raw = value.strip().replace(" ", "")
    if not raw:
        return Decimal("0")
    # Legacy clients use a decimal comma.  When both separators are present,
    # the last one is the decimal separator and the other is a thousands mark.
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    else:
        raw = raw.replace(",", ".")
    try:
        number = Decimal(raw)
    except InvalidOperation as exc:
        raise error_type(f"{field} debe ser numérico") from exc
    if not number.is_finite():
        raise error_type(f"{field} debe ser numérico")
    return number


def normalize_payload(
    payload: dict,
    *,
    boolean_fields: set[str],
    numeric_fields: set[str],
    date_fields: set[str],
    error_type: type[ValueError],
) -> dict:
    """Return a coerced copy; unknown fields are deliberately preserved."""

    def visit(key: str, value):
        if key == "items" and isinstance(value, list):
            return [visit(key, item) for item in value if item not in (None, "", {})]
        if isinstance(value, dict):
            return {child: visit(child, item) for child, item in value.items()}
        if isinstance(value, list):
            return [visit(key, item) for item in value if item not in (None, "", {})]
        if key in boolean_fields:
            return _boolean(value, key, error_type)
        if key in numeric_fields:
            return _number(value, key, error_type)
        if key in date_fields and value not in (None, ""):
            return _date(value, key, error_type)
        return value

    data = {key: visit(key, value) for key, value in payload.items()}
    document = str(data.get("cliente_numero_de_documento") or "").strip()
    if data.get("cliente_tipo_de_documento") in (None, "", "-"):
        data["cliente_tipo_de_documento"] = 0 if document == "00000000" else 1
    return data
