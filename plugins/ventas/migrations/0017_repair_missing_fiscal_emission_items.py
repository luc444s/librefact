"""A.SPEC 0054 — repair fiscal emission lines from immutable snapshots."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import text

revision = "0017"
NAMESPACE = uuid.UUID("8e9f8c1d-2b3a-4c5d-8e6f-7a8b9c0d1e2f")


def _decimal(value, quantum: str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(quantum), rounding=ROUND_HALF_UP)


def upgrade(db):
    bind = db.connection()
    emissions = bind.execute(text(
        "SELECT id, tenant_id, request_payload FROM fiscal_emissions WHERE request_payload IS NOT NULL"
    )).all()
    for emission in emissions:
        try:
            payload = json.loads(emission.request_payload)
        except (TypeError, ValueError):
            continue
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items:
            continue
        for line_number, item in enumerate(items, start=1):
            required = ("description", "quantity", "unit_value", "subtotal", "igv", "total")
            if not isinstance(item, dict) or any(key not in item or item[key] is None for key in required):
                continue
            values = {
                "id": str(uuid.uuid5(NAMESPACE, f"fiscal-emission-item:{emission.id}:{line_number}")),
                "tenant_id": emission.tenant_id,
                "emission_id": emission.id,
                "line_number": line_number,
                "description": str(item["description"]),
                "quantity": _decimal(item["quantity"], "0.0001"),
                "unit_value": _decimal(item["unit_value"], "0.00000001"),
                "discount": _decimal(item.get("discount", 0), "0.01"),
                "subtotal": _decimal(item["subtotal"], "0.01"),
                "igv": _decimal(item["igv"], "0.01"),
                "tax_rate": _decimal(item.get("tax_rate", 0), "0.01"),
                "total": _decimal(item["total"], "0.01"),
                "tax_affectation_code": str(item.get("tax_affectation_code") or "10"),
                "unit_code": item.get("unit_code"), "sku": item.get("sku"),
                "product_code": item.get("product_code"),
                "snapshot_json": json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
            }
            bind.execute(text("""INSERT INTO fiscal_emission_items
                (id, tenant_id, emission_id, line_number, description, quantity, unit_value, discount,
                 subtotal, igv, tax_rate, total, tax_affectation_code, unit_code, sku, product_code, snapshot_json)
                VALUES (:id, :tenant_id, :emission_id, :line_number, :description, :quantity, :unit_value,
                 :discount, :subtotal, :igv, :tax_rate, :total, :tax_affectation_code, :unit_code, :sku,
                 :product_code, :snapshot_json)
                ON CONFLICT (emission_id, line_number) DO NOTHING"""), values)


def downgrade(db):
    # Immutable audit copies are intentionally retained on rollback.
    pass
