from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from plugins.nubefact_compat.backend.services.contract import ContractError, normalize
from plugins.nubefact_compat.backend.services.dates import parse_date

INVOICE = {
    "operacion": "generar_comprobante",
    "tipo_de_comprobante": "1",
    "serie": "F001",
    "numero": "1",
    "cliente_tipo_de_documento": "6",
    "cliente_numero_de_documento": "20100070970",
    "cliente_denominacion": "CLIENTE",
    "items": [{"descripcion": "PRODUCTO", "cantidad": "1", "total": "118"}],
}

EXPECTED = date(2026, 12, 9)

ACCEPTED = [
    "09-12-2026",
    "9-12-2026",
    "09/12/2026",
    "9/12/2026",
    "09.12.2026",
    "2026-12-09",
    "2026/12/09",
    "2026.12.09",
    "09-12-26",
    "9/12/26",
    "20261209",
    "09122026",
    "2026-12-09T00:00:00",
    "2026-12-09T00:00:00.000Z",
    "2026-12-09T05:00:00-05:00",
    "2026-12-09 00:00:00",
    "09-12-2026 00:00:00",
    "09/12/2026 00:00:00",
    "09-DIC-2026",
    "9 de diciembre de 2026",
    20261209,
]


@pytest.mark.parametrize("raw", ACCEPTED)
def test_parse_date_accepts_extremely_lax_shapes(raw):
    assert parse_date(raw) == EXPECTED, raw


def test_parse_date_accepts_unix_timestamp():
    timestamp = 1796770800
    assert parse_date(timestamp) == datetime.fromtimestamp(timestamp, tz=UTC).date()


def test_parse_date_accepts_excel_serial():
    assert parse_date(45700) == date(2025, 2, 12)


@pytest.mark.parametrize("raw", ["", None, "no-es-fecha", "31-02-2026", 123, True])
def test_parse_date_rejects_impossible_values(raw):
    with pytest.raises((TypeError, ValueError)):
        parse_date(raw)


def test_strict_normalization_accepts_flexible_issue_date():
    payload = {**INVOICE, "fecha_de_emision": "2026-12-09T00:00:00"}
    assert normalize(payload)["fecha_de_emision"] == "09-12-2026"


def test_strict_normalization_keeps_the_same_error_for_impossible_dates():
    payload = {**INVOICE, "fecha_de_emision": "31-02-2026"}
    with pytest.raises(ContractError, match="fecha_de_emision debe tener formato DD-MM-YYYY"):
        normalize(payload)
