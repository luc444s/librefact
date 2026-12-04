from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import FiscalEmission, FiscalEmissionItem


def _decimal(value: object, quantum: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise ValueError("Línea fiscal incompleta")
    try:
        return Decimal(str(value)).quantize(Decimal(quantum), rounding=ROUND_HALF_UP)
    except Exception as exc:
        raise ValueError("Importe inválido en línea fiscal") from exc


def _values(item: object) -> dict:
    if not isinstance(item, dict):
        raise ValueError("Línea inválida en snapshot fiscal")
    required = ("description", "quantity", "unit_value", "subtotal", "igv", "total")
    if any(key not in item or item[key] is None for key in required):
        raise ValueError("Línea fiscal incompleta")
    return {
        "description": str(item["description"]),
        "quantity": _decimal(item["quantity"], "0.0001"),
        "unit_value": _decimal(item["unit_value"], "0.00000001"),
        "discount": _decimal(item.get("discount", 0), "0.01"),
        "subtotal": _decimal(item["subtotal"], "0.01"),
        "igv": _decimal(item["igv"], "0.01"),
        "tax_rate": _decimal(item.get("tax_rate", 0), "0.01"),
        "total": _decimal(item["total"], "0.01"),
        "tax_affectation_code": str(item.get("tax_affectation_code") or "10"),
        "unit_code": item.get("unit_code"),
        "sku": item.get("sku"),
        "product_code": item.get("product_code"),
        "snapshot_json": json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
    }


def materialize(db: Session, *, emission: FiscalEmission) -> list[FiscalEmissionItem]:
    """Persist missing immutable fiscal lines from an emission snapshot."""
    if not emission.request_payload:
        raise ValueError("Snapshot fiscal no encontrado")
    try:
        payload = json.loads(emission.request_payload)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Snapshot fiscal inválido") from exc
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("Snapshot fiscal sin líneas")

    values = [_values(item) for item in items]  # Validate before adding anything.
    existing = {
        row.line_number: row
        for row in db.scalars(
            select(FiscalEmissionItem).where(FiscalEmissionItem.emission_id == emission.id)
        )
    }
    for line_number, line_values in enumerate(values, start=1):
        if line_number not in existing:
            row = FiscalEmissionItem(
                tenant_id=emission.tenant_id,
                emission_id=emission.id,
                line_number=line_number,
                **line_values,
            )
            db.add(row)
            existing[line_number] = row
    db.flush()
    return [existing[number] for number in range(1, len(items) + 1)]
