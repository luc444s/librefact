"""Backfill Nubefact documents into the fiscal domain and retire the store.

The migration never opens SUNAT transport.  Every historical row is converted
into the same domain shape the public API now writes; rows whose data cannot be
reconstructed safely are left out rather than guessed.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import inspect, select, text

revision = "0003"
down_revision = "0002"

_ROOT = Path(__file__).resolve().parents[3]
_ACCEPTED = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
_EMISSION_STATUSES = _ACCEPTED + ("REJECTED", "UNKNOWN", "PENDING", "ERROR")
_DOCUMENT_TYPES = {"01": "FACTURA", "03": "BOLETA"}


def _json(value):
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _integration(row):
    return SimpleNamespace(
        tenant_id=row["tenant_id"],
        environment=row["environment"],
        issuer_ruc=row["issuer_ruc"],
    )


def _write(root: Path, bytes_value: bytes) -> tuple[str, str]:
    absolute = _ROOT / root
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_bytes(bytes_value)
    return str(root), hashlib.sha256(bytes_value).hexdigest()


def _backfill_artifacts(model, row: dict, *, document_type: str, document_prefix: str) -> None:
    xml_base64 = row.get("xml_base64")
    if xml_base64:
        try:
            raw = base64.b64decode(xml_base64, validate=True)
        except (TypeError, ValueError):
            raw = None
        if raw:
            relative = (
                Path("storage") / "sunat" / "xml" / row["issuer_ruc"] / document_prefix
                / f"{row['series']}-{row['number']}"
                / f"{row['issuer_ruc']}-{document_prefix}-{row['series']}-{row['number']}.xml"
            )
            path, digest = _write(relative, raw)
            model.xml_path = path
            if hasattr(model, "xml_signed_hash"):
                model.xml_signed_hash = digest
            if hasattr(model, "xml_filename"):
                model.xml_filename = Path(path).name
            if hasattr(model, "xml_size"):
                model.xml_size = len(raw)
            if hasattr(model, "xml_saved_at"):
                model.xml_saved_at = datetime.now(UTC)
            if hasattr(model, "xml_hash"):
                model.xml_hash = digest
    cdr_base64 = row.get("cdr_zip_base64")
    if cdr_base64:
        try:
            raw = base64.b64decode(cdr_base64, validate=True)
        except (TypeError, ValueError):
            raw = None
        if raw:
            relative = (
                Path("storage") / "sunat" / "cdr" / row["issuer_ruc"] / document_prefix
                / f"{row['series']}-{row['number']}"
                / f"{row['issuer_ruc']}-{document_prefix}-{row['series']}-{row['number']}.zip"
            )
            path, digest = _write(relative, raw)
            if hasattr(model, "cdr_zip_path"):
                model.cdr_zip_path = path
                model.cdr_zip_hash = digest
                model.cdr_zip_size = len(raw)
                model.cdr_saved_at = datetime.now(UTC)
            if hasattr(model, "cdr_path"):
                model.cdr_path = path
                model.cdr_hash = digest


def _backfill_document(db, row: dict) -> None:
    from plugins.nubefact_compat.backend.services import mapper
    from plugins.nubefact_compat.backend.services.order_bridge import (
        CompatibilityConflict,
        create_order_from_nubefact,
        document_view,
    )
    from plugins.ventas.facturacion.backend.models import FiscalEmission
    from plugins.ventas.facturacion.backend.services import emission_items

    data = _json(row["payload_json"])
    if not data:
        return
    document_type = _DOCUMENT_TYPES[row["sunat_type"]]
    existing = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.tenant_id == row["tenant_id"],
            FiscalEmission.document_series == row["series"],
            FiscalEmission.document_number == row["number"],
        )
    )
    if existing is not None:
        return

    data.setdefault("tipo_de_comprobante", 1 if row["sunat_type"] == "01" else 2)
    data.setdefault("serie", row["series"])
    data.setdefault("numero", row["number"])
    integration = _integration(row)
    try:
        order = create_order_from_nubefact(
            db, integration, data, strict_series=False
        )
    except CompatibilityConflict:
        return

    payload = _json(row["adapter_payload_json"])
    if not payload:
        try:
            payload = mapper.to_adapter(data, row["issuer_ruc"])
        except Exception:  # noqa: BLE001 - preserve what can be reconstructed
            payload = document_view(data)

    status = row["tax_status"] if row["tax_status"] in _EMISSION_STATUSES else "UNKNOWN"
    emission = FiscalEmission(
        tenant_id=row["tenant_id"],
        order_id=order.id,
        document_type=document_type,
        document_series=row["series"],
        document_number=int(row["number"]),
        status=status,
        environment=row["environment"],
        cdr_zip_base64=row["cdr_zip_base64"],
        cdr_response_code=row["cdr_code"],
        cdr_description=row["cdr_description"],
        sunat_description=row["cdr_description"],
        request_payload=json.dumps(payload),
        attempt_count=1,
        last_attempt_at=row.get("updated_at"),
    )
    _backfill_artifacts(
        emission, row, document_type=document_type, document_prefix=row["sunat_type"]
    )
    db.add(emission)
    db.flush()
    try:
        emission_items.materialize(db, emission=emission)
    except ValueError:
        pass


def _note_model(sunat_type: str):
    from plugins.ventas.facturacion.backend.models import FiscalCreditNote, FiscalDebitNote

    return FiscalCreditNote if sunat_type == "07" else FiscalDebitNote


def _backfill_note_items(db, note, emission, data: dict, mechanism: str) -> None:
    from plugins.ventas.facturacion.backend.models import (
        FiscalCreditNoteItem,
        FiscalDebitNoteItem,
        FiscalEmissionItem,
    )

    sources = list(
        db.scalars(
            select(FiscalEmissionItem)
            .where(FiscalEmissionItem.emission_id == emission.id)
            .order_by(FiscalEmissionItem.line_number)
        )
    )
    for index, item in enumerate(data.get("items") or []):
        if index >= len(sources):
            break
        source = sources[index]
        if note.__class__.__name__ == "FiscalCreditNote":
            db.add(
                FiscalCreditNoteItem(
                    tenant_id=note.tenant_id,
                    credit_note_id=note.id,
                    emission_item_id=source.id,
                    line_number=source.line_number,
                    description=source.description,
                    quantity=item.get("cantidad") or source.quantity,
                    unit_value=item.get("valor_unitario") or source.unit_value,
                    subtotal=item.get("subtotal") or source.subtotal,
                    igv=item.get("igv") or source.igv,
                    tax_rate=item.get("porcentaje_de_igv") or source.tax_rate,
                    total=item.get("total") or source.total,
                    tax_affectation_code=source.tax_affectation_code,
                    adjustment_kind=mechanism,
                )
            )
        else:
            db.add(
                FiscalDebitNoteItem(
                    tenant_id=note.tenant_id,
                    debit_note_id=note.id,
                    emission_item_id=source.id,
                    line_number=source.line_number,
                    description=source.description,
                    taxable=item.get("subtotal") or source.subtotal,
                    igv=item.get("igv") or source.igv,
                    total=item.get("total") or source.total,
                    tax_rate=item.get("porcentaje_de_igv") or source.tax_rate,
                    tax_affectation_code=source.tax_affectation_code,
                )
            )


def _backfill_note(db, row: dict) -> None:
    from plugins.nubefact_compat.backend.services.note_bridge import build_request
    from plugins.nubefact_compat.backend.services.order_bridge import find_emission_by_reference
    from plugins.ventas.facturacion.backend.credit_notes.catalog import reason_rule
    from plugins.ventas.facturacion.backend.models import FiscalSequence

    data = _json(row["payload_json"])
    if not data:
        return
    model = _note_model(row["sunat_type"])
    existing = db.scalar(
        select(model).where(
            model.tenant_id == row["tenant_id"],
            model.environment == row["environment"],
            model.issuer_ruc == row["issuer_ruc"],
            model.series == row["series"],
            model.number == int(row["number"]),
        )
    )
    if existing is not None:
        return

    data.setdefault("tipo_de_comprobante", 3 if row["sunat_type"] == "07" else 4)
    data.setdefault("serie", row["series"])
    data.setdefault("numero", row["number"])
    integration = _integration(row)
    emission = find_emission_by_reference(db, integration, data)
    if emission is None:
        return
    try:
        request = build_request(db, emission, data)
        rule = reason_rule(request["reason_code"])
    except Exception:  # noqa: BLE001 - data insufficient to reconstruct
        return

    payload = _json(row["adapter_payload_json"])
    if not payload:
        return
    totals = payload.get("totals") or {}
    total = float(totals.get("total") or data.get("total") or 0)
    taxable = float(totals.get("taxable") or 0)
    igv = float(totals.get("igv") or 0)
    currency = str((payload.get("document") or {}).get("currency") or "PEN")
    status = row["tax_status"] if row["tax_status"] in _ACCEPTED + ("REJECTED", "UNKNOWN", "PENDING") else "UNKNOWN"
    response = _json(row["adapter_response_json"]) or {
        "cdr_code": row["cdr_code"],
        "cdr_description": row["cdr_description"],
    }
    common = dict(
        tenant_id=row["tenant_id"],
        environment=row["environment"],
        issuer_ruc=row["issuer_ruc"],
        series=row["series"],
        number=int(row["number"]),
        currency=currency,
        reason_code=request["reason_code"],
        reason=request["reason"],
        affected_document_type="03" if emission.document_type == "BOLETA" else "01",
        affected_series=emission.document_series,
        affected_number=emission.document_number,
        total=total,
        mechanism=rule.mechanism,
        snapshot_json=json.dumps(payload),
        payload_hash=hashlib.sha256(
            json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        idempotency_key=f"nubefact:{row['sunat_type']}:{row['series']}:{row['number']}",
        transport_status=row["transport_status"] or "PENDING",
        tax_status=status,
        cdr_code=row["cdr_code"],
        response_json=json.dumps(response),
    )
    if row["sunat_type"] == "07":
        from plugins.ventas.facturacion.backend.models import FiscalCreditNote

        note = FiscalCreditNote(
            affected_emission_id=emission.id,
            monetary_effect=total,
            taxable_effect=taxable,
            igv_effect=igv,
            catalog_version="09-v1",
            **common,
        )
    else:
        from plugins.ventas.facturacion.backend.models import FiscalDebitNote

        note = FiscalDebitNote(
            affected_emission_id=emission.id,
            taxable=taxable,
            igv=igv,
            catalog_version="10-v1",
            **common,
        )
    db.add(note)
    db.flush()
    _backfill_artifacts(note, row, document_type="", document_prefix=row["sunat_type"])
    _backfill_note_items(db, note, emission, data, rule.mechanism)

    sequence = db.scalar(
        select(FiscalSequence).where(
            FiscalSequence.tenant_id == row["tenant_id"],
            FiscalSequence.issuer_ruc == row["issuer_ruc"],
            FiscalSequence.environment == row["environment"],
            FiscalSequence.document_type == row["sunat_type"],
            FiscalSequence.series == row["series"],
        )
    )
    if sequence is None:
        db.add(
            FiscalSequence(
                tenant_id=row["tenant_id"],
                issuer_ruc=row["issuer_ruc"],
                environment=row["environment"],
                document_type=row["sunat_type"],
                series=row["series"],
                next_number=int(row["number"]) + 1,
            )
        )
    elif sequence.next_number < int(row["number"]) + 1:
        sequence.next_number = int(row["number"]) + 1


def _close_external_jobs(db) -> None:
    bind = db.connection()
    if not inspect(bind).has_table("fiscal_jobs"):
        return
    db.execute(
        text(
            """
            UPDATE fiscal_jobs
               SET status = 'CANCELLED',
                   last_error_code = 'EXTERNAL_DOCUMENT_RETIRED',
                   completed_at = COALESCE(completed_at, now()),
                   updated_at = now()
             WHERE status IN ('PENDING', 'RUNNING', 'RETRY_WAIT')
               AND (job_type = 'EXTERNAL_DOCUMENT_RECONCILIATION'
                    OR entity_type = 'NUBEFACT_REQUEST')
            """
        )
    )


def upgrade(db) -> None:
    bind = db.connection()
    if not inspect(bind).has_table("nubefact_requests"):
        _close_external_jobs(db)
        return

    rows = [
        dict(row)
        for row in db.execute(text("SELECT * FROM nubefact_requests")).mappings().all()
        if row.get("operation") == "generar_comprobante"
    ]
    # Invoices/boletas first: notes resolve them as their affected document.
    ordered = [row for row in rows if row.get("sunat_type") in ("01", "03")]
    ordered += [row for row in rows if row.get("sunat_type") in ("07", "08")]
    for record in ordered:
        try:
            with db.begin_nested():
                if record.get("sunat_type") in ("01", "03"):
                    _backfill_document(db, record)
                else:
                    _backfill_note(db, record)
        except Exception:  # noqa: BLE001 - one bad historical row must not abort the rest
            continue

    _close_external_jobs(db)
    db.flush()
    bind.execute(text("DROP TABLE IF EXISTS nubefact_requests"))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS nubefact_requests (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                environment VARCHAR(16) NOT NULL,
                issuer_ruc VARCHAR(11) NOT NULL,
                operation VARCHAR(32) NOT NULL,
                sunat_type VARCHAR(2) NOT NULL,
                series VARCHAR(4) NOT NULL,
                number INTEGER NOT NULL,
                payload_hash VARCHAR(64) NOT NULL,
                payload_json TEXT NOT NULL,
                response_json TEXT NOT NULL,
                domain_kind VARCHAR(32),
                domain_id VARCHAR(36),
                transport_status VARCHAR(24) NOT NULL DEFAULT 'PREPARED',
                tax_status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
                adapter_payload_json TEXT,
                adapter_response_json TEXT,
                xml_base64 TEXT,
                cdr_zip_base64 TEXT,
                cdr_code VARCHAR(16),
                cdr_description TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_nubefact_fiscal_identity UNIQUE
                    (tenant_id, environment, issuer_ruc, sunat_type, series, number)
            )
            """
        )
    )
