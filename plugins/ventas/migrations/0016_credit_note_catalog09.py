"""A.SPEC 0053 — immutable fiscal lines and Catálogo 09 adjustment metadata."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP

from sqlalchemy import text

revision = "0016"

CENT = Decimal("0.01")
ZERO = Decimal("0")
NAMESPACE = uuid.UUID("8e9f8c1d-2b3a-4c5d-8e6f-7a8b9c0d1e2f")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    if not weights:
        return []
    weight_sum = sum(weights, ZERO)
    if weight_sum <= 0:
        weights = [Decimal("1") for _ in weights]
        weight_sum = Decimal(len(weights))
    total_cents = int((_money(total) * 100).to_integral_value(rounding=ROUND_HALF_UP))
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


def _line_values(item: dict) -> dict:
    quantity = Decimal(str(item.get("quantity", 1) or 1))
    total = _money(item.get("total"))
    igv = _money(item.get("igv", 0))
    subtotal = _money(item.get("subtotal")) if item.get("subtotal") is not None else _money(total - igv)
    if subtotal == 0 and total > 0:
        subtotal = _money(total - igv)
    tax_rate = Decimal(str(item.get("tax_rate", 0) or 0))
    if tax_rate == 0 and subtotal > 0 and igv > 0:
        tax_rate = (igv * 100 / subtotal).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    unit_value = item.get("unit_value")
    if unit_value is None:
        discount = Decimal(str(item.get("discount", 0) or 0))
        unit_value = ((subtotal + discount) / quantity) if quantity > 0 else ZERO
    return {
        "description": str(item.get("description") or ""),
        "quantity": quantity,
        "unit_value": Decimal(str(unit_value)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP),
        "discount": _money(item.get("discount", 0)),
        "subtotal": subtotal,
        "igv": igv,
        "tax_rate": tax_rate,
        "total": _money(subtotal + igv) if total == 0 else total,
        "tax_affectation_code": str(item.get("tax_affectation_code") or "10"),
        "unit_code": item.get("unit_code"),
        "sku": item.get("sku"),
        "product_code": item.get("product_code"),
    }


def upgrade(db):
    bind = db.connection()
    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_emission_items (
      id VARCHAR(36) PRIMARY KEY,
      tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
      emission_id VARCHAR(36) NOT NULL REFERENCES fiscal_emissions(id),
      line_number INTEGER NOT NULL,
      description TEXT NOT NULL,
      quantity NUMERIC(14,4) NOT NULL,
      unit_value NUMERIC(18,8) NOT NULL,
      discount NUMERIC(14,2) NOT NULL DEFAULT 0,
      subtotal NUMERIC(14,2) NOT NULL,
      igv NUMERIC(14,2) NOT NULL DEFAULT 0,
      tax_rate NUMERIC(5,2) NOT NULL DEFAULT 0,
      total NUMERIC(14,2) NOT NULL,
      tax_affectation_code VARCHAR(2) NOT NULL DEFAULT '10',
      unit_code VARCHAR(3),
      sku VARCHAR(100),
      product_code VARCHAR(100),
      snapshot_json TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      CONSTRAINT uq_fiscal_emission_item_line UNIQUE (emission_id, line_number))"""))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_emission_items_emission ON fiscal_emission_items(emission_id)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_emission_items_tenant ON fiscal_emission_items(tenant_id)"))

    bind.execute(text("""CREATE TABLE IF NOT EXISTS fiscal_credit_note_items (
      id VARCHAR(36) PRIMARY KEY,
      tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
      credit_note_id VARCHAR(36) NOT NULL REFERENCES fiscal_credit_notes(id),
      emission_item_id VARCHAR(36) NOT NULL REFERENCES fiscal_emission_items(id),
      line_number INTEGER NOT NULL,
      description TEXT NOT NULL,
      quantity NUMERIC(14,4) NOT NULL DEFAULT 0,
      unit_value NUMERIC(18,8) NOT NULL DEFAULT 0,
      subtotal NUMERIC(14,2) NOT NULL DEFAULT 0,
      igv NUMERIC(14,2) NOT NULL DEFAULT 0,
      tax_rate NUMERIC(5,2) NOT NULL DEFAULT 0,
      total NUMERIC(14,2) NOT NULL DEFAULT 0,
      tax_affectation_code VARCHAR(2) NOT NULL DEFAULT '10',
      adjustment_kind VARCHAR(24) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      CONSTRAINT uq_credit_note_item_source UNIQUE (credit_note_id, emission_item_id))"""))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_credit_note_items_note ON fiscal_credit_note_items(credit_note_id)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_fiscal_credit_note_items_source ON fiscal_credit_note_items(emission_item_id)"))

    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS mechanism VARCHAR(32) NOT NULL DEFAULT 'FULL_REVERSAL'"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS catalog_version VARCHAR(16) NOT NULL DEFAULT '09-v1'"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS monetary_effect NUMERIC(14,2) NOT NULL DEFAULT 0"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS taxable_effect NUMERIC(14,2) NOT NULL DEFAULT 0"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS igv_effect NUMERIC(14,2) NOT NULL DEFAULT 0"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS adjustment_json TEXT"))
    bind.execute(text("ALTER TABLE fiscal_credit_notes ADD COLUMN IF NOT EXISTS source_snapshot_hash VARCHAR(64)"))

    # Deterministic backfill from the immutable fiscal snapshot.  A rerun finds
    # the same UUID per (emission, line) and does nothing.
    emissions = bind.execute(text(
        "SELECT id, tenant_id, request_payload FROM fiscal_emissions WHERE request_payload IS NOT NULL"
    )).all()
    for emission in emissions:
        try:
            snapshot = json.loads(emission.request_payload)
        except (TypeError, ValueError):
            continue
        for index, item in enumerate(snapshot.get("items") or [], start=1):
            if not isinstance(item, dict):
                continue
            values = _line_values(item)
            item_id = str(uuid.uuid5(NAMESPACE, f"fiscal-emission-item:{emission.id}:{index}"))
            bind.execute(
                text("""INSERT INTO fiscal_emission_items
                  (id, tenant_id, emission_id, line_number, description, quantity, unit_value, discount,
                   subtotal, igv, tax_rate, total, tax_affectation_code, unit_code, sku, product_code,
                   snapshot_json)
                  VALUES (:id, :tenant_id, :emission_id, :line_number, :description, :quantity, :unit_value,
                   :discount, :subtotal, :igv, :tax_rate, :total, :tax_affectation_code, :unit_code, :sku,
                   :product_code, :snapshot_json)
                  ON CONFLICT (emission_id, line_number) DO NOTHING"""),
                {
                    "id": item_id,
                    "tenant_id": emission.tenant_id,
                    "emission_id": emission.id,
                    "line_number": index,
                    "description": values["description"],
                    "quantity": values["quantity"],
                    "unit_value": values["unit_value"],
                    "discount": values["discount"],
                    "subtotal": values["subtotal"],
                    "igv": values["igv"],
                    "tax_rate": values["tax_rate"],
                    "total": values["total"],
                    "tax_affectation_code": values["tax_affectation_code"],
                    "unit_code": values["unit_code"],
                    "sku": values["sku"],
                    "product_code": values["product_code"],
                    "snapshot_json": json.dumps(item, sort_keys=True, ensure_ascii=False),
                },
            )
    # Backfill existing credit notes emitted before this A.SPEC.  The only
    # production reason so far is 01/02 full reversal, but the fallback keeps
    # the totals consistent for any historical reason.
    notes = bind.execute(text(
        """SELECT id, tenant_id, affected_emission_id, total, reason_code
           FROM fiscal_credit_notes
           WHERE monetary_effect = 0 AND total > 0"""
    )).all()
    for note in notes:
        lines = bind.execute(
            text("""SELECT id, line_number, description, quantity, unit_value, subtotal, igv, total,
                           tax_rate, tax_affectation_code
                    FROM fiscal_emission_items WHERE emission_id = :emission_id
                    ORDER BY line_number"""),
            {"emission_id": note.affected_emission_id},
        ).all()
        total = _money(note.total)
        gross_parts = _allocate(total, [_money(line.total) for line in lines])
        taxable_sum = ZERO
        igv_sum = ZERO
        for line, gross in zip(lines, gross_parts):
            line_total = _money(line.total)
            taxable = _money(gross * _money(line.subtotal) / line_total) if line_total > 0 else ZERO
            igv = gross - taxable
            taxable_sum += taxable
            igv_sum += igv
            bind.execute(
                text("""INSERT INTO fiscal_credit_note_items
                  (id, tenant_id, credit_note_id, emission_item_id, line_number, description, quantity,
                   unit_value, subtotal, igv, tax_rate, total, tax_affectation_code, adjustment_kind)
                  VALUES (:id, :tenant_id, :credit_note_id, :emission_item_id, :line_number, :description,
                   :quantity, :unit_value, :subtotal, :igv, :tax_rate, :total, :tax_affectation_code,
                   :adjustment_kind)
                  ON CONFLICT DO NOTHING"""),
                {
                    "id": str(uuid.uuid5(NAMESPACE, f"credit-note-item:{note.id}:{line.id}")),
                    "tenant_id": note.tenant_id,
                    "credit_note_id": note.id,
                    "emission_item_id": line.id,
                    "line_number": line.line_number,
                    "description": line.description,
                    "quantity": line.quantity,
                    "unit_value": line.unit_value,
                    "subtotal": taxable,
                    "igv": igv,
                    "tax_rate": line.tax_rate,
                    "total": gross,
                    "tax_affectation_code": line.tax_affectation_code,
                    "adjustment_kind": "FULL_REVERSAL",
                },
            )
        bind.execute(
            text("""UPDATE fiscal_credit_notes
                    SET monetary_effect = :monetary, taxable_effect = :taxable, igv_effect = :igv,
                        mechanism = 'FULL_REVERSAL', catalog_version = '09-v1'
                    WHERE id = :id"""),
            {"monetary": total, "taxable": taxable_sum, "igv": igv_sum, "id": note.id},
        )
    bind.execute(text("UPDATE fiscal_credit_notes SET monetary_effect = total WHERE monetary_effect = 0 AND total > 0"))


def downgrade(db):
    bind = db.connection()
    note_count = bind.execute(text("SELECT count(*) FROM fiscal_credit_notes")).scalar() or 0
    if note_count:
        raise RuntimeError("Cannot remove Catálogo 09 structure while credit notes exist")
    bind.execute(text("DROP TABLE IF EXISTS fiscal_credit_note_items"))
    bind.execute(text("DROP TABLE IF EXISTS fiscal_emission_items"))
    for column in (
        "mechanism",
        "catalog_version",
        "monetary_effect",
        "taxable_effect",
        "igv_effect",
        "adjustment_json",
        "source_snapshot_hash",
    ):
        bind.execute(text(f"ALTER TABLE fiscal_credit_notes DROP COLUMN IF EXISTS {column}"))
