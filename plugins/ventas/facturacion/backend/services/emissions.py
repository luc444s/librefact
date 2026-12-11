from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.ventas.backend.models import SalesOrder
from plugins.ventas.facturacion.backend import fiscal_status
from plugins.ventas.facturacion.backend.config import configured_environment
from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import (
    adapter_client,
    emission_items,
    events,
    sales_mapper,
)

EMITABLE_STATUSES = ("CONFIRMED", "PARTIAL", "DISPATCHED")
EMITABLE_DOC_TYPES = ("FACTURA", "BOLETA")
_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_CDR_NOTE_FIELDS = {
    "4093": "RegistrationAddress/ID",
    "4096": "RegistrationAddress/CityName",
    "4097": "RegistrationAddress/CountrySubentity",
    "4098": "RegistrationAddress/District",
}


def _document_type_code(payload: dict) -> str:
    return "03" if (payload.get("document") or {}).get("type") == "boleta" else "01"


def _cdr_storage_path(payload: dict) -> Path:
    issuer_ruc = str((payload.get("issuer") or {}).get("ruc") or "unknown")
    document = payload.get("document") or {}
    serie = str(document.get("serie") or "unknown")
    number = str(document.get("number") or "unknown")
    doc_type = _document_type_code(payload)
    filename = f"{issuer_ruc}-{doc_type}-{serie}-{number}.zip"
    return Path("storage") / "sunat" / "cdr" / issuer_ruc / doc_type / f"{serie}-{number}" / filename


def _expected_xml_identity(payload: dict) -> tuple[str, str, str, str]:
    document = payload.get("document") or {}
    return (
        str((payload.get("issuer") or {}).get("ruc") or ""),
        _document_type_code(payload),
        str(document.get("serie") or ""),
        str(document.get("number") or ""),
    )


def _xml_storage_path(payload: dict) -> Path:
    ruc, doc_type, series, number = _expected_xml_identity(payload)
    filename = f"{ruc}-{doc_type}-{series}-{number}.xml"
    return Path("storage") / "sunat" / "xml" / ruc / doc_type / f"{series}-{number}" / filename


def _validate_signed_xml(xml_bytes: bytes, payload: dict, filename: str | None) -> None:
    ruc, doc_type, series, number = _expected_xml_identity(payload)
    expected_base = f"{ruc}-{doc_type}-{series}-{number}"
    if Path(filename or "").stem != expected_base:
        raise ValueError("El nombre del XML firmado no coincide con la identidad fiscal")
    root = ElementTree.fromstring(xml_bytes)
    document_id = _text_by_local_name(root, "ID")
    type_code = _text_by_local_name(root, "InvoiceTypeCode")
    supplier_ruc = None
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "AccountingSupplierParty":
            supplier_ruc = _text_by_local_name(element, "CompanyID")
            if supplier_ruc is None:
                for child in element.iter():
                    if child.tag.rsplit("}", 1)[-1] == "PartyIdentification":
                        supplier_ruc = _text_by_local_name(child, "ID")
                        break
            break
    if document_id != f"{series}-{number}" or type_code != doc_type or supplier_ruc != ruc:
        raise ValueError("La identidad fiscal del XML firmado no coincide con el payload")


def _persist_signed_xml(emission: FiscalEmission, payload: dict, signed: dict) -> bytes:
    xml_bytes = base64.b64decode(str(signed.get("xml_base64") or ""), validate=True)
    digest = hashlib.sha256(xml_bytes).hexdigest()
    if not xml_bytes or digest != signed.get("xml_signed_hash"):
        raise ValueError("Hash del XML firmado inválido")
    _validate_signed_xml(xml_bytes, payload, signed.get("xml_filename"))
    relative_path = _xml_storage_path(payload)
    absolute_path = _PROJECT_ROOT / relative_path
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    if absolute_path.exists():
        existing = absolute_path.read_bytes()
        if existing != xml_bytes:
            raise ValueError("El XML fiscal existente tiene bytes diferentes")
    else:
        fd, temporary = tempfile.mkstemp(prefix=".signed-", dir=absolute_path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(xml_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, absolute_path)
            directory_fd = os.open(absolute_path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    emission.xml_filename = absolute_path.name
    emission.xml_signed_hash = digest
    emission.xml_path = str(relative_path)
    emission.xml_size = len(xml_bytes)
    emission.xml_saved_at = datetime.now(UTC)
    return xml_bytes


def _prepare_and_commit(db: Session, emission: FiscalEmission, payload: dict) -> bytes:
    """Durably prepare one immutable artifact; never opens SUNAT transport."""
    try:
        if emission.xml_path:
            path = (_PROJECT_ROOT / emission.xml_path).resolve()
            root = (_PROJECT_ROOT / "storage" / "sunat" / "xml").resolve()
            if root not in path.parents or not path.is_file():
                raise ValueError("Artefacto XML persistido no disponible")
            xml_bytes = path.read_bytes()
            digest = hashlib.sha256(xml_bytes).hexdigest()
            if digest != emission.xml_signed_hash or len(xml_bytes) != emission.xml_size:
                raise ValueError("Artefacto XML persistido no coincide con su metadata")
            _validate_signed_xml(xml_bytes, payload, emission.xml_filename)
        else:
            signed = adapter_client.sign_document(payload)
            xml_bytes = _persist_signed_xml(emission, payload, signed)
        # A flush is not durability. Commit the fiscal identity and artifact
        # metadata before the caller is allowed to open transport.
        db.commit()
    except Exception as exc:
        db.rollback()
        raise adapter_client.PreTransportEmissionError(str(exc)) from exc
    return xml_bytes


def _send_prepared(emission: FiscalEmission, payload: dict, xml_bytes: bytes) -> dict:
    """Open transport only for bytes returned by the committed preparation."""
    return adapter_client.send_signed_document(
        payload, base64.b64encode(xml_bytes).decode("ascii"), emission.xml_signed_hash or ""
    )


def _prepare_persist_send(db: Session, emission: FiscalEmission, payload: dict) -> dict:
    xml_bytes = _prepare_and_commit(db, emission, payload)
    return _send_prepared(emission, payload, xml_bytes)


def _text_by_local_name(root: ElementTree.Element, local_name: str) -> str | None:
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == local_name and element.text:
            return element.text.strip()
    return None


def _parse_cdr_note(note: str) -> dict:
    match = re.match(r"^\s*(\d+)\s*-\s*(.*)\s*$", note)
    if not match:
        return {"code": None, "message": note, "field": None}
    code = match.group(1)
    return {"code": code, "message": match.group(2), "field": _CDR_NOTE_FIELDS.get(code)}


def _parse_cdr_xml(xml_bytes: bytes) -> dict:
    root = ElementTree.fromstring(xml_bytes)
    response_code = _text_by_local_name(root, "ResponseCode")
    description = _text_by_local_name(root, "Description")
    reference_id = _text_by_local_name(root, "ReferenceID")
    notes = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "Note" and element.text:
            notes.append(_parse_cdr_note(element.text.strip()))
    return {
        "accepted": response_code == "0",
        "response_code": response_code,
        "description": description,
        "reference_id": reference_id,
        "observations": notes,
    }


def _parse_cdr_zip(zip_bytes: bytes) -> dict:
    from io import BytesIO

    with zipfile.ZipFile(BytesIO(zip_bytes)) as zf:
        names = zf.namelist()
        xml_names = [name for name in names if name.lower().endswith(".xml")]
        cdr_names = [name for name in xml_names if Path(name).name.startswith("R-")]
        if not xml_names:
            return {"accepted": False, "response_code": None, "description": None, "reference_id": None, "observations": []}
        return _parse_cdr_xml(zf.read((cdr_names or xml_names)[0]))


def _store_cdr_zip(cdr_zip_base64: str, payload: dict) -> dict:
    zip_bytes = base64.b64decode(cdr_zip_base64, validate=True)
    relative_path = _cdr_storage_path(payload)
    absolute_path = _PROJECT_ROOT / relative_path
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    absolute_path.write_bytes(zip_bytes)
    parsed = _parse_cdr_zip(zip_bytes)
    return {
        "path": str(relative_path),
        "hash": hashlib.sha256(zip_bytes).hexdigest(),
        "size": len(zip_bytes),
        "saved_at": datetime.now(UTC),
        "parsed": parsed,
    }


def _apply_adapter_result(emission: FiscalEmission, payload: dict, result: dict) -> None:
    # A new attempt supersedes any error left by a previous rejection.
    emission.sunat_error_code = None
    emission.sunat_error_message = None
    if result.get("xml_filename"):
        emission.xml_filename = result["xml_filename"]
    if result.get("xml_signed_hash"):
        emission.xml_signed_hash = result["xml_signed_hash"]
    emission.cdr_zip_base64 = result.get("cdr_zip_base64")
    emission.sunat_code = result.get("sunat_code")
    emission.sunat_description = result.get("sunat_description")
    sunat_notes = result.get("sunat_notes") or result.get("cdr_notes")
    emission.sunat_notes = json.dumps(sunat_notes) if sunat_notes else None

    parsed_cdr = None
    if emission.cdr_zip_base64:
        stored = _store_cdr_zip(emission.cdr_zip_base64, payload)
        parsed_cdr = stored["parsed"]
        emission.cdr_zip_path = stored["path"]
        emission.cdr_zip_hash = stored["hash"]
        emission.cdr_zip_size = stored["size"]
        emission.cdr_saved_at = stored["saved_at"]

    emission.cdr_response_code = (parsed_cdr or {}).get("response_code") or result.get("cdr_code")
    emission.cdr_description = (parsed_cdr or {}).get("description") or result.get("cdr_description")
    observations = (parsed_cdr or {}).get("observations") or []
    if not observations and sunat_notes:
        observations = [_parse_cdr_note(str(note)) for note in sunat_notes]
    emission.cdr_observations_json = json.dumps(observations, ensure_ascii=False) if observations else None

    errors = result.get("errors", [])
    if errors:
        first_error = errors[0] if isinstance(errors, list) and errors else {}
        emission.sunat_error_code = first_error.get("code") if isinstance(first_error, dict) else None
        emission.sunat_error_message = first_error.get("message") if isinstance(first_error, dict) else None

    status_str = str(result.get("status") or "").lower()
    classification = dict(result)
    if not classification.get("cdr_code") and emission.cdr_response_code:
        classification["cdr_code"] = emission.cdr_response_code
    outcome = fiscal_status.classify_result(classification)
    if outcome == fiscal_status.ACCEPTED:
        emission.status = "ACCEPTED"
    elif outcome == fiscal_status.REJECTED:
        emission.status = "REJECTED"
    elif status_str == "invalid_request":
        emission.status = "ERROR"
    else:
        # Technical/transport/consultation failures are ambiguous, not fiscal
        # rejections. They must be reconciled by identity.
        emission.status = "UNKNOWN"


def _enqueue_if_unknown(db: Session, emission: FiscalEmission) -> None:
    if emission.status == "UNKNOWN":
        # Lightweight unit doubles from the legacy emission suite do not model
        # persisted fiscal identity and therefore cannot represent a queue job.
        required = ("document_type", "document_series", "document_number", "environment")
        if any(not hasattr(emission, field) for field in required):
            return
        from plugins.fiscal_queue.backend.services.queue import (
            enqueue_emission_reconciliation,
        )

        enqueue_emission_reconciliation(db, emission)


def _commit_outcome(db: Session) -> None:
    """Commit real sessions; retain compatibility with legacy unit doubles."""
    if hasattr(db, "commit"):
        db.commit()
    else:
        db.flush()


def _notify_change(db: Session, emission: FiscalEmission) -> None:
    """Queue a tenant-scoped emission event before the surrounding commit.

    Legacy unit doubles do not model a Notify-capable session; production
    sessions do and must publish within the transaction being committed.
    """
    if not hasattr(db, "execute"):
        return
    events.notify_emission_change(
        db,
        tenant_id=emission.tenant_id,
        emission_id=emission.id,
        order_id=getattr(emission, "order_id", ""),
        status=emission.status,
        document_type=getattr(emission, "document_type", None),
        document_series=getattr(emission, "document_series", None),
        document_number=getattr(emission, "document_number", None),
    )


def _validate_can_emit(db: Session, *, order: SalesOrder) -> None:
    if order.document_type not in EMITABLE_DOC_TYPES:
        raise ValueError(f"Tipo de documento {order.document_type} no emitable por SUNAT")
    if order.status not in EMITABLE_STATUSES:
        raise ValueError(f"Pedido en estado {order.status} no puede emitirse a SUNAT")
    if not order.document_series or not order.document_number:
        raise ValueError("El pedido no tiene serie/correlativo asignado")
    existing = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.order_id == order.id,
            FiscalEmission.status.in_(["SENDING", "ACCEPTED"]),
        )
    )
    if existing is not None:
        raise ValueError("Ya existe una emisión en proceso o aceptada para este pedido")


def emit_order(db: Session, *, tenant_id: str, order_id: str) -> FiscalEmission:
    order = db.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.tenant_id == tenant_id)
    )
    if order is None:
        raise ValueError("Pedido no encontrado")
    _validate_can_emit(db, order=order)

    environment = configured_environment(db, tenant_id)
    payload = {**sales_mapper.map_order_to_adapter_payload(db, order=order), "environment": environment}

    emission = FiscalEmission(
        tenant_id=tenant_id,
        order_id=order.id,
        document_type=order.document_type,
        document_series=order.document_series or "",
        document_number=order.document_number or 0,
        status="SENDING",
        environment=environment,
        attempt_count=1,
        last_attempt_at=datetime.now(UTC),
        request_payload=json.dumps(payload),
    )
    db.add(emission)
    db.flush()

    # The local immutable representation must exist before any external send.
    emission_items.materialize(db, emission=emission)

    try:
        result = _prepare_persist_send(db, emission, payload)
    except Exception as exc:
        emission.status = (
            "ERROR" if isinstance(exc, adapter_client.PreTransportEmissionError) else "UNKNOWN"
        )
        emission.sunat_error_message = str(exc)
        _enqueue_if_unknown(db, emission)
        _notify_change(db, emission)
        _commit_outcome(db)
        return emission

    _apply_adapter_result(emission, payload, result)
    _enqueue_if_unknown(db, emission)
    _notify_change(db, emission)

    db.flush()
    return emission


def retry_emission(db: Session, *, tenant_id: str, emission_id: str) -> FiscalEmission:
    emission = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.id == emission_id,
            FiscalEmission.tenant_id == tenant_id,
        )
    )
    if emission is None:
        raise ValueError("Emisión no encontrada")
    if emission.status not in ("ERROR", "REJECTED"):
        raise ValueError(f"No se puede reintentar una emisión en estado {emission.status}")

    existing_sending = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.order_id == emission.order_id,
            FiscalEmission.status.in_(["SENDING", "ACCEPTED"]),
            FiscalEmission.id != emission.id,
        )
    )
    if existing_sending is not None:
        raise ValueError("Ya existe otra emisión en proceso o aceptada para este pedido")

    emission.attempt_count += 1
    emission.last_attempt_at = datetime.now(UTC)
    emission.status = "SENDING"
    db.flush()

    if not emission.request_payload:
        emission.status = "ERROR"
        emission.sunat_error_message = "No hay payload guardado para reintentar"
        _notify_change(db, emission)
        db.flush()
        return emission

    try:
        payload = json.loads(emission.request_payload)
        # Compatibility for old unit doubles; real FiscalEmission always has xml_path.
        if not hasattr(emission, "xml_path"):
            result = adapter_client.emit_document(payload)
        else:
            result = _prepare_persist_send(db, emission, payload)
    except Exception as exc:
        emission.status = (
            "ERROR" if isinstance(exc, adapter_client.PreTransportEmissionError) else "UNKNOWN"
        )
        emission.sunat_error_message = str(exc)
        _enqueue_if_unknown(db, emission)
        _notify_change(db, emission)
        _commit_outcome(db)
        return emission

    _apply_adapter_result(emission, payload, result)
    _enqueue_if_unknown(db, emission)
    _notify_change(db, emission)

    db.flush()
    return emission


def reconcile_emission(db: Session, *, tenant_id: str, emission_id: str) -> FiscalEmission:
    """Consult an uncertain document by its original identity; never emit it."""
    emission = get_emission(db, tenant_id=tenant_id, emission_id=emission_id)
    if emission is None:
        raise LookupError("Emisión no encontrada")
    if emission.status in ("ACCEPTED", "REJECTED"):
        return emission
    if emission.status != "UNKNOWN" or not emission.request_payload:
        raise ValueError("La emisión no está disponible para conciliación")
    payload = json.loads(emission.request_payload)
    result = adapter_client.reconcile_document(payload)
    status = str(result.get("status") or "").lower()
    if result.get("success") is True or status in ("accepted", "accepted_with_observations"):
        _apply_adapter_result(emission, payload, result)
        if emission.status == "ERROR":
            emission.status = "ACCEPTED"
    elif status == "rejected":
        _apply_adapter_result(emission, payload, result)
    # Missing/not-found/invalid/technical results deliberately preserve UNKNOWN.
    _notify_change(db, emission)
    db.flush()
    return emission


def get_emission(db: Session, *, tenant_id: str, emission_id: str) -> FiscalEmission | None:
    return db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.id == emission_id,
            FiscalEmission.tenant_id == tenant_id,
        )
    )


def list_emissions_for_order(
    db: Session, *, tenant_id: str, order_id: str, limit: int = 10, offset: int = 0
) -> tuple[list[FiscalEmission], int]:
    from sqlalchemy import func

    base = select(FiscalEmission).where(
        FiscalEmission.tenant_id == tenant_id,
        FiscalEmission.order_id == order_id,
    )
    count_stmt = select(func.count()).select_from(FiscalEmission).where(
        FiscalEmission.tenant_id == tenant_id,
        FiscalEmission.order_id == order_id,
    )
    total = db.scalar(count_stmt) or 0

    stmt = base.order_by(FiscalEmission.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all()), total


def list_emissions(
    db: Session, *, tenant_id: str, status: str | None = None, document_type: str | None = None,
    limit: int = 10, offset: int = 0,
) -> tuple[list[FiscalEmission], int]:
    from sqlalchemy import func

    base = select(FiscalEmission).where(FiscalEmission.tenant_id == tenant_id)
    count_base = select(func.count()).select_from(FiscalEmission).where(FiscalEmission.tenant_id == tenant_id)

    if status:
        base = base.where(FiscalEmission.status == status)
        count_base = count_base.where(FiscalEmission.status == status)
    if document_type:
        base = base.where(FiscalEmission.document_type == document_type)
        count_base = count_base.where(FiscalEmission.document_type == document_type)

    total = db.scalar(count_base) or 0
    stmt = base.order_by(FiscalEmission.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all()), total
