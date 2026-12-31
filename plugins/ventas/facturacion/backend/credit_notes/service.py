from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.fiscal_queue.backend.services import queue as fiscal_queue
from plugins.ventas.facturacion.backend import fiscal_status
from plugins.ventas.facturacion.backend.config import configured_environment
from plugins.ventas.facturacion.backend.models import (
    FiscalCreditNote,
    FiscalCreditNoteItem,
    FiscalEmission,
    FiscalEmissionItem,
    FiscalSequence,
)
from plugins.ventas.facturacion.backend.services import (
    adapter_client,
    artifact_archive,
    emission_items,
)

from . import calculation
from .catalog import CATALOG_VERSION, MECHANISM_PAYMENT_TERMS, reason_rule

ROOT = Path(__file__).resolve().parents[5]
RESERVED_TAX_STATUSES = ("PENDING", "UNKNOWN", "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
ARTIFACT_KEYS = {
    "xml": ("xml_base64", "xml", "application/xml"),
    "cdr": ("cdr_zip_base64", "zip", "application/zip"),
    "pdf": ("pdf_base64", "pdf", "application/pdf"),
}


class ConflictError(ValueError):
    pass


ADJUSTABLE_DOCUMENT_TYPES = ("FACTURA", "BOLETA")
ACCEPTED_SOURCE_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")


def _affected_sunat_type(emission: FiscalEmission) -> str:
    return "03" if emission.document_type == "BOLETA" else "01"


def _expected_series_prefix(emission: FiscalEmission) -> str:
    return "B" if emission.document_type == "BOLETA" else "F"


def _validate_affected_series(emission: FiscalEmission, series: str) -> None:
    expected = _expected_series_prefix(emission)
    if not series.upper().startswith(expected):
        raise ValueError(
            f"La serie {series} no corresponde a una {emission.document_type.lower()}; "
            f"debe empezar con {expected}."
        )


def _canonical(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _is_accepted(result: dict) -> bool:
    code = result.get("cdr_code") or result.get("sunat_code")
    return result.get("success") is True or str(code) == "0"


def _cdr_notes(result: dict) -> list:
    notes = result.get("cdr_notes") or result.get("sunat_notes") or []
    return notes if isinstance(notes, list) else [notes]


def _artifact_folder(note: FiscalCreditNote) -> Path:
    return Path("storage/sunat/credit-notes") / note.issuer_ruc / f"{note.series}-{note.number}"


def _persist_artifact(note: FiscalCreditNote, kind: str, encoded: str) -> None:
    _, suffix, _ = ARTIFACT_KEYS[kind]
    raw = base64.b64decode(encoded, validate=True)
    relative = _artifact_folder(note) / f"{note.issuer_ruc}-07-{note.series}-{note.number}.{suffix}"
    absolute = ROOT / relative
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_bytes(raw)
    setattr(note, f"{kind}_path", str(relative))
    setattr(note, f"{kind}_hash", hashlib.sha256(raw).hexdigest())


def _render_note_pdf(note: FiscalCreditNote) -> bytes | None:
    try:
        from plugins.ventas.facturacion.backend.services import document_preview
        from plugins.ventas.facturacion.backend.services.fiscal_pdf import (
            render_fiscal_document_pdf,
        )
        from plugins.ventas.facturacion.backend.services.fiscal_qr import (
            digest_value_from_xml_path,
        )

        snapshot = json.loads(note.snapshot_json) if note.snapshot_json else {}
        digest_value = digest_value_from_xml_path(
            getattr(note, "xml_path", None), root=ROOT
        )
        preview = document_preview.build_credit_note_preview(
            note, snapshot, digest_value=digest_value
        )
        return render_fiscal_document_pdf(preview)
    except Exception:  # noqa: BLE001 - fall back to minimal printable representation
        return None


def _ensure_pdf(note: FiscalCreditNote) -> None:
    """Create the printable note representation when it does not exist."""
    if note.pdf_path:
        return
    rendered = _render_note_pdf(note)
    if rendered is not None:
        pdf = rendered
    else:
        text = f"NOTA DE CREDITO  {note.series}-{note.number}  TOTAL {note.total} {note.currency}"
        stream = f"BT /F1 12 Tf 50 760 Td ({text}) Tj ET".encode("latin-1", "replace")
        objects = [
            b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj",
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj",
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>endobj",
            b"4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj",
            b"5 0 obj<</Length " + str(len(stream)).encode() + b">>stream\n" + stream + b"\nendstream endobj",
        ]
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objects:
            offsets.append(len(pdf))
            pdf.extend(obj + b"\n")
        xref = len(pdf)
        pdf.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
        for offset in offsets[1:]:
            pdf.extend(f"{offset:010d} 00000 n \n".encode())
        pdf.extend(f"trailer<</Size {len(objects)+1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode())
    relative = _artifact_folder(note) / f"{note.issuer_ruc}-07-{note.series}-{note.number}.pdf"
    absolute = ROOT / relative
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_bytes(pdf)
    note.pdf_path, note.pdf_hash = str(relative), hashlib.sha256(pdf).hexdigest()


def _mark_accepted(note: FiscalCreditNote, result: dict) -> None:
    note.transport_status = "DELIVERED"
    note.tax_status = "ACCEPTED_WITH_OBSERVATIONS" if _cdr_notes(result) else "ACCEPTED"


def _apply_result(note: FiscalCreditNote, result: dict) -> None:
    result = dict(result)
    previous = json.loads(note.response_json) if note.response_json else {}
    previous_accepted = fiscal_status.has_valid_accepted_evidence(
        previous, root=ROOT, cdr_path=note.cdr_path, cdr_hash=note.cdr_hash
    )
    outcome = fiscal_status.classify_result(result)
    note.attempt_count += 1

    if outcome == fiscal_status.UNCERTAIN and previous_accepted:
        note.response_json = _canonical(
            fiscal_status.preserved_accepted_response(
                previous, result, reason="uncertain_consultation"
            )
        )
        if note.transport_status != "DELIVERED":
            note.transport_status = "RECONCILING"
        return
    if outcome == fiscal_status.REJECTED and previous_accepted:
        note.response_json = _canonical(
            fiscal_status.preserved_accepted_response(
                previous, result, reason="conflicting_rejection_without_new_cdr"
            )
        )
        return

    if outcome != fiscal_status.UNCERTAIN:
        result = {**previous, **result}
    note.response_json = _canonical(result)

    if outcome == fiscal_status.UNCERTAIN:
        note.transport_status = "TIMEOUT" if result.get("timeout") else "RECONCILING"
        note.tax_status = "UNKNOWN"
        return

    note.cdr_code = result.get("cdr_code") or result.get("sunat_code")

    for kind, (key, _, _) in ARTIFACT_KEYS.items():
        encoded = result.get(key)
        if encoded:
            _persist_artifact(note, kind, encoded)

    # The printable representation is separate from the SUNAT transport and
    # must exist even when the note is rejected.
    _ensure_pdf(note)

    if outcome == fiscal_status.ACCEPTED:
        missing = [kind for kind in ("xml", "cdr") if not getattr(note, f"{kind}_path")]
        if missing:
            result["artifact_error"] = (
                "SUNAT accepted the document but the adapter response omitted "
                + ", ".join(ARTIFACT_KEYS[kind][0] for kind in missing)
                + "; artifacts must be repaired without re-sending."
            )
            note.response_json = _canonical(result)
            note.transport_status = "DELIVERED"
            note.tax_status = "UNKNOWN"
            return
        _mark_accepted(note, result)
        return

    # A fiscal rejection exists only when a CDR with a non-zero code was
    # verified. Transport errors never reach this branch.
    note.transport_status = "DELIVERED"
    note.tax_status = "REJECTED"


def _safe_enqueue_note_artifacts(db: Session, note: FiscalCreditNote) -> None:
    try:
        artifact_archive.enqueue_note_artifacts(db, note, root=ROOT)
    except Exception as exc:  # noqa: BLE001 - outbox must never block notes
        artifact_archive._log(
            "r2_archive_enqueue_failed",
            entity_id=getattr(note, "id", None),
            error_type=type(exc).__name__,
        )


def preflight(db: Session, *, tenant_id: str, emission: FiscalEmission, request: dict) -> tuple[dict, str, str]:
    """Perform all fallible validation before locking/reserving a fiscal number."""
    if not emission.request_payload:
        raise LookupError("Snapshot fiscal no encontrado")
    snapshot = json.loads(emission.request_payload)
    ruc = snapshot.get("issuer", {}).get("ruc")
    environment = (emission.environment or "").upper()
    deployment_environment = configured_environment(db, tenant_id)
    if environment not in ("BETA", "PRODUCTION"):
        raise ValueError("No se puede demostrar el entorno fiscal del comprobante")
    if environment != deployment_environment:
        raise ValueError(
            f"El comprobante afectado pertenece a {environment} y el despliegue opera en {deployment_environment}"
        )
    if not ruc or not snapshot.get("document", {}).get("currency") or not snapshot.get("totals"):
        raise LookupError("Snapshot fiscal incompleto")
    configured = db.scalar(select(ConfigDocumentSeries.id).where(
        ConfigDocumentSeries.tenant_id == tenant_id,
        ConfigDocumentSeries.document_type.in_(("NOTA_CREDITO", "07")),
        ConfigDocumentSeries.series == request["series"],
        ConfigDocumentSeries.is_active.is_(True),
    ))
    if configured is None:
        raise ValueError("Serie 07 activa no encontrada")
    certificate = db.scalar(select(ConfigSunatCertificate).where(
        ConfigSunatCertificate.tenant_id == tenant_id, ConfigSunatCertificate.ruc == ruc
    ))
    if certificate is None:
        raise ValueError("Certificado SUNAT no configurado para el emisor")
    now = datetime.now(UTC)
    not_before = certificate.not_before if certificate.not_before.tzinfo else certificate.not_before.replace(tzinfo=UTC)
    not_after = certificate.not_after if certificate.not_after.tzinfo else certificate.not_after.replace(tzinfo=UTC)
    if not certificate.sol_user.strip() or not certificate.fingerprint_sha256.strip():
        raise ValueError("Certificado o credenciales SOL persistidas incompletas")
    if not_before > now or not_after <= now:
        raise ValueError("Certificado SUNAT fuera de vigencia")
    adapter_client.preflight()
    return snapshot, ruc, environment


def _normalized_request(request: dict) -> dict:
    return {key: value for key, value in request.items() if value is not None}


def _line_states(db: Session, emission: FiscalEmission) -> list[calculation.LineState]:
    items = list(
        db.scalars(
            select(FiscalEmissionItem)
            .where(FiscalEmissionItem.emission_id == emission.id)
            .order_by(FiscalEmissionItem.line_number)
            .with_for_update()
        )
    )
    if not items:
        raise LookupError("Líneas fiscales originales no encontradas")

    reserved = db.execute(
        select(FiscalCreditNoteItem, FiscalCreditNote.tax_status)
        .join(FiscalCreditNote, FiscalCreditNote.id == FiscalCreditNoteItem.credit_note_id)
        .where(
            FiscalCreditNote.affected_emission_id == emission.id,
            FiscalCreditNote.tax_status.in_(RESERVED_TAX_STATUSES),
        )
    ).all()
    amounts: dict[str, Decimal] = {}
    taxables: dict[str, Decimal] = {}
    igvs: dict[str, Decimal] = {}
    quantities: dict[str, Decimal] = {}
    for item_row, _status in reserved:
        key = item_row.emission_item_id
        amounts[key] = amounts.get(key, Decimal(0)) + Decimal(item_row.total or 0)
        taxables[key] = taxables.get(key, Decimal(0)) + Decimal(item_row.subtotal or 0)
        igvs[key] = igvs.get(key, Decimal(0)) + Decimal(item_row.igv or 0)
        if item_row.adjustment_kind in ("FULL_REVERSAL", "FULL_RETURN", "PARTIAL_RETURN"):
            quantities[key] = quantities.get(key, Decimal(0)) + Decimal(item_row.quantity or 0)

    states = []
    for item in items:
        original = calculation.OriginalItem(
            id=item.id,
            line_number=item.line_number,
            description=item.description,
            quantity=Decimal(item.quantity),
            unit_value=Decimal(item.unit_value),
            subtotal=Decimal(item.subtotal),
            igv=Decimal(item.igv),
            total=Decimal(item.total),
            tax_rate=Decimal(item.tax_rate),
            tax_affectation_code=item.tax_affectation_code,
            discount=Decimal(item.discount or 0),
        )
        states.append(
            calculation.LineState(
                item=original,
                reserved_amount=amounts.get(item.id, Decimal(0)),
                reserved_taxable=taxables.get(item.id, Decimal(0)),
                reserved_igv=igvs.get(item.id, Decimal(0)),
                reserved_quantity=quantities.get(item.id, Decimal(0)),
            )
        )
    return states


def _adapter_items(adjustment: calculation.Adjustment) -> list[dict]:
    items: list[dict] = []
    for effect in adjustment.line_effects:
        quantity = effect.quantity if effect.quantity > 0 else Decimal(1)
        unit_value = effect.unit_value
        if effect.quantity <= 0 and effect.taxable > 0:
            unit_value = effect.taxable
        items.append(
            {
                "description": effect.description,
                "quantity": float(quantity),
                "unit_value": float(unit_value),
                "discount": 0.0,
                "subtotal": float(effect.taxable),
                "igv": float(effect.igv),
                "tax_rate": float(effect.tax_rate),
                "tax_affectation_code": effect.tax_affectation_code or "10",
                "total": float(effect.taxable + effect.igv),
                "unit_code": "NIU",
            }
        )
    return items


def _adapter_payload(
    *,
    snapshot: dict,
    emission: FiscalEmission,
    environment: str,
    series: str,
    number: int,
    request: dict,
    adjustment: calculation.Adjustment,
) -> dict:
    document = {
        **snapshot["document"],
        "type": "credit_note",
        "serie": series,
        "number": number,
        "issue_date": date.today().isoformat(),
    }
    reference = {
        "document_type": _affected_sunat_type(emission),
        "serie": emission.document_series,
        "number": emission.document_number,
        "reason_code": request["reason_code"],
        "reason": request["reason"],
        "mechanism": adjustment.mechanism,
        "catalog_version": CATALOG_VERSION,
        "adjustments": adjustment.adjustment_json,
    }
    payload = {
        **snapshot,
        "environment": environment,
        "document": document,
        "reference": reference,
        "items": _adapter_items(adjustment),
        "totals": {
            "taxable": float(adjustment.taxable),
            "igv": float(adjustment.igv),
            "total": float(adjustment.total),
        },
    }
    if adjustment.mechanism == MECHANISM_PAYMENT_TERMS:
        payload["payment_terms"] = request["payment_terms"]
        payload["reference"]["payment_terms"] = request["payment_terms"]
    return payload


def create(db: Session, *, tenant_id: str, idempotency_key: str, request: dict) -> FiscalCreditNote:
    request = _normalized_request(request)
    digest = hashlib.sha256(_canonical(request).encode()).hexdigest()
    existing = db.scalar(
        select(FiscalCreditNote).where(
            FiscalCreditNote.tenant_id == tenant_id,
            FiscalCreditNote.idempotency_key == idempotency_key,
        )
    )
    if existing:
        if existing.payload_hash != digest:
            raise ConflictError("Idempotency-Key ya fue usada con otro payload")
        return existing

    emission = db.scalar(
        select(FiscalEmission)
        .where(
            FiscalEmission.id == request["affected_document_id"],
            FiscalEmission.tenant_id == tenant_id,
        )
        .with_for_update()
    )
    if emission is None:
        raise LookupError("Documento afectado no encontrado")
    if emission.document_type not in ADJUSTABLE_DOCUMENT_TYPES or emission.status not in ACCEPTED_SOURCE_STATUSES:
        raise ValueError("La nota requiere una factura o boleta aceptada")
    _validate_affected_series(emission, request["series"])

    # Re-check the idempotency key after acquiring the document lock so two
    # concurrent retries cannot reserve two correlativos.
    existing = db.scalar(
        select(FiscalCreditNote).where(
            FiscalCreditNote.tenant_id == tenant_id,
            FiscalCreditNote.idempotency_key == idempotency_key,
        )
    )
    if existing:
        if existing.payload_hash != digest:
            raise ConflictError("Idempotency-Key ya fue usada con otro payload")
        return existing

    snapshot, ruc, environment = preflight(db, tenant_id=tenant_id, emission=emission, request=request)
    rule = reason_rule(request["reason_code"])
    original_total = calculation.money(snapshot["totals"]["total"])
    if rule.mechanism == MECHANISM_PAYMENT_TERMS and not calculation.has_credit_terms(snapshot):
        raise ValueError("El motivo 13 solo aplica a facturas a crédito con cuotas")
    lines = _line_states(db, emission)
    try:
        adjustment = calculation.calculate_adjustment(
            rule=rule,
            request=request,
            lines=lines,
            original_total=original_total,
        )
    except calculation.AdjustmentConflict as exc:
        raise ConflictError(str(exc)) from exc

    payload = _adapter_payload(
        snapshot=snapshot,
        emission=emission,
        environment=environment,
        series=request["series"],
        number=0,
        request=request,
        adjustment=adjustment,
    )

    sequence = db.scalar(
        select(FiscalSequence)
        .where(
            FiscalSequence.tenant_id == tenant_id,
            FiscalSequence.issuer_ruc == ruc,
            FiscalSequence.environment == environment,
            FiscalSequence.document_type == "07",
            FiscalSequence.series == request["series"],
        )
        .with_for_update()
    )
    if sequence is None:
        sequence = FiscalSequence(
            tenant_id=tenant_id,
            issuer_ruc=ruc,
            environment=environment,
            document_type="07",
            series=request["series"],
            next_number=1,
        )
        db.add(sequence)
        db.flush()
    number, sequence.next_number = sequence.next_number, sequence.next_number + 1
    payload["document"]["number"] = number

    note = FiscalCreditNote(
        tenant_id=tenant_id,
        affected_emission_id=emission.id,
        environment=environment,
        issuer_ruc=ruc,
        series=sequence.series,
        number=number,
        currency=snapshot["document"]["currency"],
        reason_code=request["reason_code"],
        reason=request["reason"],
        affected_document_type=_affected_sunat_type(emission),
        affected_series=emission.document_series,
        affected_number=emission.document_number,
        total=adjustment.total,
        mechanism=adjustment.mechanism,
        catalog_version=CATALOG_VERSION,
        monetary_effect=adjustment.total,
        taxable_effect=adjustment.taxable,
        igv_effect=adjustment.igv,
        adjustment_json=_canonical(adjustment.adjustment_json) if adjustment.adjustment_json else None,
        source_snapshot_hash=hashlib.sha256((emission.request_payload or "").encode()).hexdigest(),
        snapshot_json=_canonical(payload),
        payload_hash=digest,
        idempotency_key=idempotency_key,
        transport_status="SENDING",
    )
    db.add(note)
    db.flush()

    for effect in adjustment.line_effects:
        db.add(
            FiscalCreditNoteItem(
                tenant_id=tenant_id,
                credit_note_id=note.id,
                emission_item_id=effect.source_item_id,
                line_number=effect.line_number,
                description=effect.description,
                quantity=effect.quantity,
                unit_value=effect.unit_value,
                subtotal=effect.taxable,
                igv=effect.igv,
                tax_rate=effect.tax_rate,
                total=effect.total,
                tax_affectation_code=effect.tax_affectation_code,
                adjustment_kind=effect.adjustment_kind,
            )
        )
    db.flush()

    try:
        _apply_result(note, adapter_client.emit_document(payload))
    except Exception as exc:  # noqa: BLE001 - transport outcomes are classified as UNKNOWN
        note.transport_status, note.tax_status = "UNKNOWN", "UNKNOWN"
        note.response_json = _canonical({"error": str(exc)})
        note.attempt_count += 1
    if note.tax_status == "UNKNOWN":
        # Schedule reconciliation in the same transaction that leaves the
        # note uncertain. The job can only consult, never emit.
        fiscal_queue.enqueue_note_reconciliation(db, note=note, note_type="credit")
    _safe_enqueue_note_artifacts(db, note)
    db.flush()
    return note


def get(db: Session, tenant_id: str, note_id: str) -> FiscalCreditNote | None:
    return db.scalar(select(FiscalCreditNote).where(FiscalCreditNote.id == note_id, FiscalCreditNote.tenant_id == tenant_id))


def balance(db: Session, *, tenant_id: str, affected_emission_id: str) -> dict:
    emission = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.id == affected_emission_id,
            FiscalEmission.tenant_id == tenant_id,
        )
    )
    if emission is None:
        raise LookupError("Documento afectado no encontrado")
    if not emission.request_payload:
        raise ValueError("Snapshot fiscal no encontrado")
    snapshot = json.loads(emission.request_payload)
    emission_items.materialize(db, emission=emission)
    total = calculation.money(snapshot["totals"]["total"])
    taxable = calculation.money(snapshot["totals"].get("taxable", 0))
    igv = calculation.money(snapshot["totals"].get("igv", 0))
    reserved = db.execute(
        select(
            func.coalesce(func.sum(FiscalCreditNote.monetary_effect), 0),
            func.coalesce(func.sum(FiscalCreditNote.taxable_effect), 0),
            func.coalesce(func.sum(FiscalCreditNote.igv_effect), 0),
        ).where(
            FiscalCreditNote.affected_emission_id == emission.id,
            FiscalCreditNote.tenant_id == tenant_id,
            FiscalCreditNote.tax_status.in_(RESERVED_TAX_STATUSES),
        )
    ).one()
    annulled = calculation.money(reserved[0] or 0)
    annulled_taxable = calculation.money(reserved[1] or 0)
    annulled_igv = calculation.money(reserved[2] or 0)

    lines = _line_states(db, emission)
    return {
        "affected_document_id": emission.id,
        "document_type": emission.document_type,
        "document_series": emission.document_series,
        "document_number": emission.document_number,
        "currency": snapshot["document"]["currency"],
        "total": float(total),
        "taxable": float(taxable),
        "igv": float(igv),
        "annulled": float(annulled),
        "annulled_taxable": float(annulled_taxable),
        "annulled_igv": float(annulled_igv),
        "remaining": float(max(total - annulled, Decimal(0))),
        "remaining_taxable": float(max(taxable - annulled_taxable, Decimal(0))),
        "remaining_igv": float(max(igv - annulled_igv, Decimal(0))),
        "has_credit_terms": calculation.has_credit_terms(snapshot),
        "credit_terms": calculation.credit_terms(snapshot),
        "lines": [
            {
                "source_item_id": state.item.id,
                "line_number": state.item.line_number,
                "description": state.item.description,
                "quantity": float(state.item.quantity),
                "unit_value": float(state.item.unit_value),
                "subtotal": float(state.item.subtotal),
                "igv": float(state.item.igv),
                "total": float(state.item.total),
                "tax_rate": float(state.item.tax_rate),
                "tax_affectation_code": state.item.tax_affectation_code,
                "quantity_returned": float(state.reserved_quantity),
                "quantity_remaining": float(state.remaining_quantity),
                "amount_adjusted": float(state.reserved_amount),
                "amount_remaining": float(state.remaining_amount),
            }
            for state in lines
        ],
    }


def list_notes(
    db: Session,
    *,
    tenant_id: str,
    affected_emission_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[FiscalCreditNote]:
    stmt = select(FiscalCreditNote).where(FiscalCreditNote.tenant_id == tenant_id)
    if affected_emission_id:
        stmt = stmt.where(FiscalCreditNote.affected_emission_id == affected_emission_id)
    stmt = stmt.order_by(FiscalCreditNote.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def reconcile(db: Session, tenant_id: str, note_id: str) -> FiscalCreditNote:
    note = get(db, tenant_id, note_id)
    if note is None: raise LookupError("Nota no encontrada")
    if note.tax_status != "UNKNOWN": raise ValueError("Solo una nota incierta puede conciliarse")
    payload = json.loads(note.snapshot_json)
    # Reconciliation is a read-only SUNAT consultation. It never emits.
    result = adapter_client.reconcile_document(payload)
    _apply_result(note, result)
    _safe_enqueue_note_artifacts(db, note)
    db.flush()
    return note


def repair_artifacts(db: Session, tenant_id: str, note_id: str) -> FiscalCreditNote:
    """Repair XML/CDR/PDF artifacts of an already accepted note without re-sending.

    The signed XML is rebuilt from the immutable stored snapshot and must hash to
    the value SUNAT accepted. A mismatch aborts the repair.
    """
    note = get(db, tenant_id, note_id)
    if note is None:
        raise LookupError("Nota no encontrada")

    response = json.loads(note.response_json) if note.response_json else {}
    if not _is_accepted(response) and str(note.cdr_code or "") != "0":
        raise ValueError("La nota no tiene evidencia de aceptación SUNAT")

    recorded_hash = response.get("xml_signed_hash")
    if not recorded_hash:
        raise ValueError("No existe hash XML firmado aceptado por SUNAT para verificar")

    if not note.xml_path:
        signed = adapter_client.sign_document(json.loads(note.snapshot_json))
        encoded = signed.get("xml_base64")
        if not encoded:
            raise ValueError("El adaptador no pudo reconstruir el XML firmado")
        xml = base64.b64decode(encoded, validate=True)
        computed = hashlib.sha256(xml).hexdigest()
        returned_hash = signed.get("xml_signed_hash")
        if computed != recorded_hash or returned_hash != recorded_hash:
            raise ValueError("El XML reconstruido no coincide con el hash aceptado por SUNAT")
        _persist_artifact(note, "xml", encoded)
        note.xml_hash = computed
    elif note.xml_hash and note.xml_hash != recorded_hash:
        raise ValueError("El XML almacenado no coincide con el hash aceptado por SUNAT")

    if not note.cdr_path and response.get("cdr_zip_base64"):
        _persist_artifact(note, "cdr", response["cdr_zip_base64"])

    _ensure_pdf(note)

    missing = [kind for kind in ("xml", "cdr", "pdf") if not getattr(note, f"{kind}_path")]
    if missing:
        raise ValueError("No se pudieron reconstruir los artefactos: " + ", ".join(missing))

    note.cdr_code = note.cdr_code or response.get("cdr_code") or response.get("sunat_code") or "0"
    _mark_accepted(note, response)
    _safe_enqueue_note_artifacts(db, note)
    db.flush()
    return note


def artifact(note: FiscalCreditNote, kind: str) -> tuple[str, str, bytes] | None:
    if kind not in ARTIFACT_KEYS: return None
    relative = getattr(note, f"{kind}_path")
    if not relative: return None
    path = (ROOT / relative).resolve()
    if ROOT.resolve() not in path.parents or not path.is_file(): return None
    mime = ARTIFACT_KEYS[kind][2]
    return path.name, mime, path.read_bytes()
