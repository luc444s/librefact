from decimal import Decimal

import pytest

from plugins.nubefact_compat.backend.services.contract import ContractError, normalize
from plugins.nubefact_compat.backend.services.mapper import to_adapter


def payload(**changes):
    value = {"operacion": "generar_comprobante", "tipo_de_comprobante": 1, "serie": "F001", "numero": "91",
             "fecha_de_emision": "04-12-2026", "moneda": 1, "cliente_tipo_de_documento": 6,
             "cliente_numero_de_documento": "20100070970", "cliente_denominacion": "CLIENTE",
             "porcentaje_de_igv": "18", "total_gravada": "1", "total_igv": ".18", "total": "1.18",
             "items": [{"descripcion": "SERVICIO", "cantidad": "1", "valor_unitario": "1", "subtotal": "1",
                        "igv": ".18", "total": "1.18", "tipo_de_igv": 1}]}
    value.update(changes)
    return value


def test_maps_nubefact_invoice_without_sales_dependency(monkeypatch):
    monkeypatch.setenv("LIBREFACT_SUNAT_ISSUER_LEGAL_NAME", "EMISOR")
    mapped = to_adapter(normalize(payload()), "20000000001")
    assert mapped["document"] == {"type": "invoice", "serie": "F001", "number": 91, "currency": "PEN", "issue_date": "2026-12-04"}
    assert mapped["issuer"]["ruc"] == "20000000001"
    assert mapped["items"][0]["tax_affectation_code"] == "10"
    assert mapped["totals"] == {"taxable": Decimal("1"), "igv": Decimal(".18"), "total": Decimal("1.18")}


def test_invoice_requires_ruc_customer():
    with pytest.raises(ContractError, match="RUC"):
        normalize(payload(cliente_tipo_de_documento=1, cliente_numero_de_documento="12345678"))


def test_rejects_empty_items():
    with pytest.raises(ContractError, match="items"):
        normalize(payload(items=[]))
