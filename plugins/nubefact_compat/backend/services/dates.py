"""Extremely lenient date coercion for legacy Nubefact payloads.

Legacy clients have used every date shape imaginable over the years:

* ``09-12-2026`` (documented DD-MM-YYYY);
* ``09/12/2026`` and ``09.12.2026``;
* ``2026-12-09`` and ``2026/12/09``;
* ISO datetimes such as ``2026-12-09T00:00:00``, with ``Z`` or offsets;
* dates with a trailing time, ``09-12-2026 00:00:00``;
* two-digit years, compact ``20261209`` / ``09122026``;
* Excel serial numbers and Unix timestamps.

The helper below reduces all of them to a plain ``datetime.date`` so that
callers keep their own error messages and target formats.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

_EXCEL_EPOCH = date(1899, 12, 30)
_SEPARATOR = re.compile(r"[./]")
_TEXT_SUFFIX = re.compile(
    r"[T\s]+\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$",
    re.IGNORECASE,
)
_HAS_LETTER = re.compile(r"[A-Za-z]")
_FORMATS = (
    "%d-%m-%Y",
    "%Y-%m-%d",
    "%d-%m-%y",
    "%y-%m-%d",
    "%d%m%Y",
    "%Y%m%d",
    "%d%m%y",
    "%y%m%d",
)


def _from_compact(digits: str) -> date:
    if len(digits) == 8:
        if 1900 <= int(digits[:4]) <= 2200:
            year, month, day = digits[:4], digits[4:6], digits[6:]
        else:
            day, month, year = digits[:2], digits[2:4], digits[4:]
    elif len(digits) == 6:
        if 19 <= int(digits[:2]) <= 21:
            year, month, day = f"20{digits[:2]}", digits[2:4], digits[4:]
        else:
            day, month, year = digits[:2], digits[2:4], f"20{digits[4:]}"
    else:  # pragma: no cover - guarded by _from_number
        raise ValueError(f"fecha compacta no soportada: {digits}")
    return date(int(year), int(month), int(day))


def _from_number(value: float) -> date:
    if value != int(value):
        return _EXCEL_EPOCH + timedelta(days=value)
    number = int(value)
    digits = str(number)
    if len(digits) in (6, 8):
        return _from_compact(digits)
    if len(digits) == 10:
        return datetime.fromtimestamp(number, tz=UTC).date()
    if len(digits) == 13:
        return datetime.fromtimestamp(number / 1000, tz=UTC).date()
    # Excel serials for dates after ~1927; smaller integers are treated as
    # invalid instead of silently resolving to 1905.
    if 20000 <= number <= 100000:
        return _EXCEL_EPOCH + timedelta(days=number)
    raise ValueError(f"fecha numérica no soportada: {value!r}")


def parse_date(value: object) -> date:
    """Coerce almost any date representation to ``datetime.date``.

    Raises ``ValueError`` when the value cannot be interpreted as a date.
    """

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        raise TypeError(f"fecha inválida: {value!r}")
    if isinstance(value, (int, float)):
        return _from_number(float(value))

    raw = str(value).strip()
    if not raw:
        raise ValueError("fecha vacía")

    # ISO 8601 first: handles T, Z, offsets and already-ISO dates.
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        pass

    cleaned = _TEXT_SUFFIX.sub("", raw).strip()
    cleaned = _SEPARATOR.sub("-", cleaned).strip()

    if cleaned.isdigit():
        if len(cleaned) in (6, 8):
            return _from_compact(cleaned)
        return _from_number(float(cleaned))
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return _from_number(float(cleaned))

    if _HAS_LETTER.search(cleaned):
        named_month = _spanish_month(cleaned)
        if named_month is not None:
            return named_month

    for pattern in _FORMATS:
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            continue

    raise ValueError(f"fecha inválida: {value!r}")


def _spanish_month(raw: str) -> date | None:
    """Best-effort ``09-DIC-2026`` / ``9 de diciembre de 2026`` support."""

    normalized = (
        raw.lower()
        .replace(" de ", "-")
        .replace(" del ", "-")
        .replace(" ", "-")
    )
    match = re.fullmatch(r"(\d{1,2})-([a-záéíóú]+)-(\d{2,4})", normalized)
    if match is None:
        return None
    day, month, year = match.groups()
    number = _MONTHS.get(month[:3])
    if number is None:
        return None
    full_year = int(year) if len(year) == 4 else 2000 + int(year)
    return date(full_year, number, int(day))


_MONTHS = {
    "ene": 1,
    "feb": 2,
    "mar": 3,
    "abr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dic": 12,
}
