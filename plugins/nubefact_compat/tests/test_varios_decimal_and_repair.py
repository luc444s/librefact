from __future__ import annotations

import importlib
import json
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.nubefact_compat.backend.services import mapper, order_bridge
from plugins.nubefact_compat.backend.services.contract import (
    ContractError,
    canonical,
    dumps,
    normalize,
)


def _boleta(**changes):
    value = {
        "operacion": "generar_comprobante",
        "tipo_de_comprobante": 2,
        "serie": "B001",
        "numero": "126212",
        "fecha_de_emision": "04-12-2026",
        "moneda": 1,
        "cliente_tipo_de_documento": 1,
        "cliente_numero_de_documento": "VARIOS",
        "cliente_denominacion": "VARIOS CLIENTES",
        "porcentaje_de_igv": "18",
        "total_gravada": "100.00",
        "total_igv": "18.00",
        "total": "118.01",
        "items": [{
            "descripcion": "SERVICIO",
            "cantidad": "1",
            "valor_unitario": "100",
            "subtotal": "100",
            "igv": "18",
            "total": "117.99",
            "tipo_de_igv": 1,
        }],
    }
    value.update(changes)
    return value


@pytest.mark.parametrize("raw", ["VARIOS", " varios ", "00000000"])
def test_boleta_accepts_and_normalizes_generic_dni(raw):
    data = normalize(_boleta(cliente_numero_de_documento=raw))
    assert data["cliente_numero_de_documento"] == "00000000"


def test_invoice_still_rejects_varios():
    payload = _boleta(
        tipo_de_comprobante=1,
        serie="F001",
        cliente_tipo_de_documento=6,
    )
    with pytest.raises(ContractError, match="RUC"):
        normalize(payload)


def test_note_of_boleta_normalizes_varios():
    payload = _boleta(
        tipo_de_comprobante=3,
        serie="BC01",
        documento_que_se_modifica_tipo=2,
        documento_que_se_modifica_serie="B001",
        documento_que_se_modifica_numero="1",
        tipo_de_nota_de_credito=1,
    )
    assert normalize(payload)["cliente_numero_de_documento"] == "00000000"


def test_mapper_transports_incoherent_declared_amounts_and_generic_dni():
    mapped = mapper.to_adapter(normalize(_boleta()), "20000000001")
    assert mapped["customer"]["document_number"] == "00000000"
    assert mapped["items"][0]["total"] == Decimal("117.99")
    assert mapped["totals"] == {
        "taxable": Decimal("100.00"),
        "igv": Decimal("18.00"),
        "total": Decimal("118.01"),
    }
    encoded = dumps(mapped)
    parsed = json.loads(encoded)
    assert parsed["totals"]["total"] == 118.01
    assert '"118.01"' not in encoded


def test_contract_canonical_supports_decimal_without_string_conversion():
    left = {"total": Decimal("118.00"), "igv": Decimal("18.00")}
    right = {"total": Decimal("118"), "igv": Decimal("18.000")}
    assert canonical(left) == canonical(right) == '{"igv":18,"total":118}'


def test_order_bridge_document_view_preserves_declared_totals_with_decimal():
    data = normalize(_boleta())
    view = order_bridge.document_view(data)
    assert view["customer"]["document_number"] == "00000000"
    assert view["items"][0]["total"] == Decimal("117.99")
    assert view["totals"] == {
        "taxable": Decimal("100.00"),
        "igv": Decimal("18.00"),
        "total": Decimal("118.01"),
    }


def test_apply_declared_amounts_overlays_raw_external_values():
    data = normalize(_boleta(total="118.015"))
    payload = {
        "customer": {"document_number": "00000000"},
        "items": [{"description": "SERVICIO", "quantity": 1, "unit_value": 100, "discount": 0,
                   "subtotal": 100, "igv": 18, "tax_rate": 18, "total": 118}],
        "totals": {"taxable": 100, "igv": 18, "total": 118},
    }
    result = mapper.apply_declared_amounts(payload, data)
    assert result["items"][0]["total"] == Decimal("117.99")
    assert result["totals"] == {
        "taxable": Decimal("100.00"),
        "igv": Decimal("18.00"),
        "total": Decimal("118.015"),
    }


def test_migration_repairs_error_boletas_and_associated_order_only():
    migration = importlib.import_module(
        "plugins.nubefact_compat.migrations.0006_repair_error_boletas_varios"
    )
    engine = create_engine("sqlite+pysqlite://")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE fiscal_emissions ("
            "id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36), document_type VARCHAR(20), "
            "document_series VARCHAR(4), document_number INTEGER, status VARCHAR(20), "
            "request_payload TEXT)"
        ))
        connection.execute(text(
            "CREATE TABLE ventas_orders ("
            "id VARCHAR(36) PRIMARY KEY, document_type VARCHAR(20), "
            "customer_document_number VARCHAR(32))"
        ))
        payload_varios = dumps({
            "customer": {"document_type": "1", "document_number": "VARIOS", "legal_name": "VARIOS"},
            "totals": {"total": 0},
        })
        payload_ok = dumps({
            "customer": {"document_type": "1", "document_number": "12345678"},
            "totals": {"total": 10},
        })
        connection.execute(text(
            "INSERT INTO ventas_orders VALUES ('o1', 'BOLETA', 'VARIOS'), "
            "('o2', 'BOLETA', '12345678'), ('o3', 'FACTURA', 'VARIOS')"
        ))
        rows = [
            ("e1", "o1", "BOLETA", "B001", 126212, "ERROR", payload_varios),
            ("e2", "o2", "BOLETA", "B001", 1, "ERROR", payload_ok),
            ("e3", "o3", "FACTURA", "F001", 1, "ERROR", payload_varios),
            ("e4", "o1", "BOLETA", "B001", 2, "ACCEPTED", payload_varios),
        ]
        for row in rows:
            connection.execute(text(
                "INSERT INTO fiscal_emissions VALUES (:id, :order_id, :doc_type, :series, :number, :status, :payload)"
            ), {
                "id": row[0], "order_id": row[1], "doc_type": row[2], "series": row[3],
                "number": row[4], "status": row[5], "payload": row[6],
            })

    with Session(engine) as session:
        migration.upgrade(session)
        session.commit()
        repaired = session.execute(text(
            "SELECT request_payload, status, document_number FROM fiscal_emissions WHERE id='e1'"
        )).one()
        assert repaired.status == "ERROR"
        assert repaired.document_number == 126212
        assert json.loads(repaired.request_payload)["customer"]["document_number"] == "00000000"
        untouched = session.execute(text(
            "SELECT request_payload FROM fiscal_emissions WHERE id='e2'"
        )).scalar_one()
        assert json.loads(untouched)["customer"]["document_number"] == "12345678"
        accepted = session.execute(text(
            "SELECT request_payload FROM fiscal_emissions WHERE id='e4'"
        )).scalar_one()
        assert json.loads(accepted)["customer"]["document_number"] == "VARIOS"
        order_number = session.execute(text(
            "SELECT customer_document_number FROM ventas_orders WHERE id='o1'"
        )).scalar_one()
        assert order_number == "00000000"
        other_order = session.execute(text(
            "SELECT customer_document_number FROM ventas_orders WHERE id='o3'"
        )).scalar_one()
        assert other_order == "VARIOS"
        migration.downgrade(session)
