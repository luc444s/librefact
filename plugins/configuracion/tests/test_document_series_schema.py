from __future__ import annotations

import pytest

from plugins.configuracion.backend.schemas import DocumentSeriesCreateRequest


@pytest.mark.parametrize("document_type", ["NOTA_CREDITO", "NOTA_DEBITO"])
def test_notes_accept_boleta_series(document_type: str) -> None:
    payload = DocumentSeriesCreateRequest(
        document_type=document_type,
        series="B001",
        initial_number=1,
    )
    assert payload.validated_series() == "B001"


def test_invoice_series_still_rejects_other_prefixes() -> None:
    payload = DocumentSeriesCreateRequest(
        document_type="FACTURA",
        series="B001",
        initial_number=1,
    )
    with pytest.raises(ValueError):
        payload.validated_series()
