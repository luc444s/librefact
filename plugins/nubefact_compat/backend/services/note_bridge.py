"""Translate Nubefact credit/debit notes into the existing fiscal note tables."""

from __future__ import annotations

import base64
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.credit_notes import service as credit_notes
from plugins.ventas.facturacion.backend.debit_notes import service as debit_notes
from plugins.ventas.facturacion.backend.models import (
    FiscalCreditNote,
    FiscalDebitNote,
    FiscalEmission,
    FiscalEmissionItem,
    FiscalSequence,
)

from .contract import ContractError, TYPE_CODES, canonical
from .order_bridge import (
    CompatibilityConflict,
    _ROOT,
    find_emission_by_reference,
    observations_text,
    response_base,
)


def _num(value, default: float = 0.0) -> float:
    if value in (None, ""):
        return float(default)
    return float(value)


def note_sunat_type(data: dict) -> str:
    return TYPE_CODES[data["tipo_de_comprobante"]]


def note_idempotency_key(data: dict) -> str:
    return f"nubefact:{note_sunat_type(data)}:{data['serie']}:{int(data['numero'])}"


def _model(kind: int):
    return FiscalCreditNote if kind == 3 else FiscalDebitNote


def find_note_by_identity(db: Session, integration, data: dict):
    kind = data.get("tipo_de_comprobante")
    if kind not in (3, 4):
        return None
    model = _model(kind)
    environment = str(getattr(integration, "environment", "") or "").upper()
    return db.scalar(
        select(model).where(
            model.tenant_id == integration.tenant_id,
            model.environment == environment,
            model.series == data["serie"],
            model.number == int(data["numero"]),
        )
    )


def _reason_code(data: dict, kind: int) -> str:
    raw = (
        data.get("tipo_de_nota_de_credito")
        if kind == 3
        else data.get("tipo_de_nota_de_debito")
    )
    if raw in (None, ""):
        return "01"
    try:
        return str(int(raw)).zfill(2)
    except (TypeError, ValueError):
        return str(raw).zfill(2)


def _reason(data: dict) -> str:
    return str(data.get("motivo") or data.get("observaciones") or "CORRECCION").strip()


def _amount(data: dict) -> float:
    total = _num(data.get("total"))
    if total:
        return total
    return round(sum(_num(item.get("total")) for item in data.get("items") or []), 2)


def _emission_items(db: Session, emission: FiscalEmission) -> list[FiscalEmissionItem]:
    return list(
        db.scalars(
            select(FiscalEmissionItem)
            .where(FiscalEmissionItem.emission_id == emission.id)
            .order_by(FiscalEmissionItem.line_number)
        )
    )


def _credit_lines(db: Session, emission: FiscalEmission, data: dict, mechanism: str) -> list[dict]:
    sources = _emission_items(db, emission)
    provided = data.get("items") or []
    lines = []
    for index, item in enumerate(provided):
        if index >= len(sources):
            break
        source = sources[index]
        if mechanism == "LINE_AMOUNT":
            lines.append({"source_item_id": source.id, "amount": _num(item.get("total"))})
        else:
            lines.append({"source_item_id": source.id, "quantity": _num(item.get("cantidad"))})
    if not lines:
        raise CompatibilityConflict("La nota requiere líneas y no se pudieron mapear")
    return lines


def build_request(db: Session, emission: FiscalEmission, data: dict) -> dict:
    kind = data["tipo_de_comprobante"]
    code = _reason_code(data, kind)
    request = {
        "affected_document_id": emission.id,
        "series": data["serie"],
        "reason_code": code,
        "reason": _reason(data),
    }
    if kind == 4:
        request["amount"] = _amount(data)
        return request

    from plugins.ventas.facturacion.backend.credit_notes.catalog import reason_rule

    rule = reason_rule(code)
    if rule.requires_amount:
        request["amount"] = _amount(data)
    elif rule.requires_lines:
        request["lines"] = _credit_lines(db, emission, data, rule.mechanism)
    elif rule.requires_descriptions:
        raise CompatibilityConflict(
            "El motivo descriptivo 03 no puede reconstruirse desde el payload Nubefact"
        )
    elif rule.requires_payment_terms:
        raise CompatibilityConflict(
            "El motivo de condiciones de pago 13 no puede reconstruirse desde el payload Nubefact"
        )
    return request


def _request_digest(request: dict) -> str:
    normalized = {key: value for key, value in request.items() if value is not None}
    return hashlib.sha256(canonical(normalized).encode()).hexdigest()


def _ensure_sequence(
    db: Session, *, emission: FiscalEmission, series: str, number: int, document_type: str
) -> None:
    payload = json.loads(emission.request_payload or "{}")
    ruc = str((payload.get("issuer") or {}).get("ruc") or "")
    environment = (emission.environment or "").upper()
    if len(ruc) != 11 or environment not in ("BETA", "PRODUCTION"):
        raise CompatibilityConflict("Identidad fiscal del comprobante afectado incompleta")
    sequence = db.scalar(
        select(FiscalSequence)
        .where(
            FiscalSequence.tenant_id == emission.tenant_id,
            FiscalSequence.issuer_ruc == ruc,
            FiscalSequence.environment == environment,
            FiscalSequence.document_type == document_type,
            FiscalSequence.series == series,
        )
        .with_for_update()
    )
    if sequence is None:
        sequence = FiscalSequence(
            tenant_id=emission.tenant_id,
            issuer_ruc=ruc,
            environment=environment,
            document_type=document_type,
            series=series,
            next_number=number,
        )
        db.add(sequence)
        db.flush()
        return
    if sequence.next_number > number:
        raise CompatibilityConflict(
            f"El correlativo {series}-{number} ya fue utilizado por otra nota"
        )
    if sequence.next_number < number:
        sequence.next_number = number
        db.flush()


def _artifact_path(relative_path: str | None):
    if not relative_path:
        return None
    path = (_ROOT / relative_path).resolve()
    root = _ROOT.resolve()
    if root not in path.parents or not path.is_file():
        return None
    return path


def _read_b64(relative_path: str | None) -> str | None:
    path = _artifact_path(relative_path)
    if path is None:
        return None
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _zip_artifact(relative_path: str | None, name: str) -> str | None:
    path = _artifact_path(relative_path)
    if path is None:
        return None
    from .order_bridge import _zip_bytes

    return _zip_bytes(name, path.read_bytes())


def _note_response_json(note) -> dict:
    if not note.response_json:
        return {}
    try:
        value = json.loads(note.response_json)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def response_from_note(data: dict, note, kind: int) -> dict:
    status = note.tax_status or "PENDING"
    response = response_base(data, status=status)
    stored = _note_response_json(note)
    code = note.cdr_code or stored.get("cdr_code") or stored.get("sunat_code")
    notes = stored.get("cdr_notes") or stored.get("sunat_notes")
    if isinstance(notes, list):
        notes_text = observations_text(json.dumps(notes))
    else:
        notes_text = str(notes) if notes else None
    xml_name = f"{note.issuer_ruc}-{note.document_type}-{note.series}-{note.number}.xml"
    pdf_name = f"{note.issuer_ruc}-{note.document_type}-{note.series}-{note.number}.pdf"
    response.update(
        {
            "sunat_description": (
                stored.get("cdr_description")
                or stored.get("description")
                or stored.get("sunat_description")
                or response["sunat_description"]
            ),
            "sunat_note": notes_text,
            "sunat_responsecode": (
                code if status not in ("PENDING", "SENDING", "UNKNOWN") else None
            ),
            "sunat_soap_error": stored.get("error") or "",
            "xml_zip_base64": _zip_artifact(note.xml_path, xml_name),
            "cdr_zip_base64": _read_b64(note.cdr_path),
            "pdf_zip_base64": _zip_artifact(note.pdf_path, pdf_name),
            "codigo_hash": note.xml_hash,
        }
    )
    return response


def create_note_from_nubefact(db: Session, integration, data: dict):
    kind = data["tipo_de_comprobante"]
    emission = find_emission_by_reference(db, integration, data)
    if emission is None:
        raise LookupError("Comprobante afectado no encontrado")

    request = build_request(db, emission, data)
    existing = find_note_by_identity(db, integration, data)
    if existing is not None:
        if existing.payload_hash != _request_digest(request):
            raise CompatibilityConflict("La nota ya existe con otro contenido fiscal")
        return existing

    document_type = "07" if kind == 3 else "08"
    _ensure_sequence(
        db,
        emission=emission,
        series=data["serie"],
        number=int(data["numero"]),
        document_type=document_type,
    )
    service = credit_notes if kind == 3 else debit_notes
    try:
        return service.create(
            db,
            tenant_id=integration.tenant_id,
            idempotency_key=note_idempotency_key(data),
            request=request,
        )
    except service.ConflictError as exc:
        raise CompatibilityConflict(str(exc)) from exc
    except ValueError as exc:
        raise ContractError(str(exc)) from exc


def consult_note(db: Session, integration, data: dict):
    note = find_note_by_identity(db, integration, data)
    if note is None:
        raise LookupError("Comprobante no encontrado")
    if note.tax_status == "UNKNOWN":
        kind = data["tipo_de_comprobante"]
        service = credit_notes if kind == 3 else debit_notes
        try:
            note = service.reconcile(db, integration.tenant_id, note.id)
        except Exception:  # noqa: BLE001 - consultation never re-sends
            pass
    return note
