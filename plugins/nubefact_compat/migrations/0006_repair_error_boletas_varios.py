"""Repair ERROR boletas sent with the legacy generic customer document ``VARIOS``.

Only request payloads and associated SalesOrder customer document numbers are
normalized to the canonical DNI ``00000000``. Status, correlative, artifacts
and fiscal identity are preserved, and no SUNAT transport is opened.
"""

from __future__ import annotations

import json

from sqlalchemy import text

revision = "0006"
down_revision = "0005"


def _varios(value) -> bool:
    return str(value or "").strip().upper() == "VARIOS"


def upgrade(db) -> None:
    bind = db.connection()
    rows = bind.execute(
        text(
            "SELECT id, order_id, request_payload FROM fiscal_emissions "
            "WHERE document_type = 'BOLETA' AND status = 'ERROR' "
            "AND request_payload IS NOT NULL"
        )
    ).all()
    for emission_id, order_id, raw_payload in rows:
        try:
            payload = json.loads(raw_payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        customer = payload.get("customer")
        if not isinstance(customer, dict):
            continue
        if str(customer.get("document_type")) != "1":
            continue
        if not _varios(customer.get("document_number")):
            continue
        customer["document_number"] = "00000000"
        bind.execute(
            text("UPDATE fiscal_emissions SET request_payload = :payload WHERE id = :id"),
            {
                "payload": json.dumps(payload, ensure_ascii=False),
                "id": emission_id,
            },
        )
        if order_id:
            bind.execute(
                text(
                    "UPDATE ventas_orders SET customer_document_number = '00000000' "
                    "WHERE id = :order_id AND document_type = 'BOLETA' "
                    "AND UPPER(TRIM(customer_document_number)) = 'VARIOS'"
                ),
                {"order_id": order_id},
            )


def downgrade(db) -> None:
    # ``00000000`` is the canonical SUNAT generic DNI; there is no honest
    # textual inverse because ``VARIOS`` is not a valid fiscal document number.
    return None
