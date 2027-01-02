from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from plugins.ventas.backend.models import SalesOrder
from plugins.ventas.facturacion.backend import fiscal_status
from plugins.ventas.facturacion.backend.config import configured_environment
from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import (
    adapter_client,
    artifact_archive,
    emission_items,
    events,
    sales_mapper,
)

EMITABLE_STATUSES = ("CONFIRMED", "PARTIAL", "DISPATCHED")
EMITABLE_DOC_TYPES = ("FACTURA", "BOLETA")
PRETRANSPORT_RETRY_BATCH_ENV = "LIBREFACT_FISCAL_PRETRANSPORT_RETRY_BATCH"
DEFAULT_PRETRANSPORT_RETRY_BATCH = 5
MAX_PRETRANSPORT_RETRY_BATCH = 20
_PRETRANSPORT_ERROR_MARKER = "/app/services/greenter-adapter"
_PRETRANSPORT_ERROR_PREFIX = "No se pudo contactar al adaptador fiscal"
_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_CDR_NOTE_FIELDS = {
    "4093": "RegistrationAddress/ID",
    "4096": "RegistrationAddress/CityName",
    "4097": "RegistrationAddress/CountrySubentity",
    "4098": "RegistrationAddress/District",
}


def _public_lookup_fields(payload: dict) -> tuple[str | None, Decimal | None]:
    """Extract denormalized public lookup values, tolerating bad payloads."""
    try:
        issuer = payload.get("issuer") if isinstance(payload, dict) else None
        ruc = str(issuer.get("ruc") or "") if isinstance(issuer, dict) else ""
        issuer_ruc = ruc if re.fullmatch(r"\d{11}", ruc) else None
    except Exception:  # noqa: BLE001 - lookup fields must never block emission
        issuer_ruc = None
    try:
        totals = payload.get("totals") if isinstance(payload, dict) else None
        raw_total = totals.get("total") if isinstance(totals, dict) else None
        if raw_total is None or isinstance(raw_total, bool):
            total_amount = None
        else:
            value = Decimal(str(raw_total))
            if not value.is_finite() or value < 0:
                total_amount = None
            else:
                total_amount = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        total_amount = None
    except Exception:  # noqa: BLE001 - lookup fields must never block emission
        total_amount = None
    return issuer_ruc, total_amount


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


def _pdf_storage_path(payload: dict) -> Path:
    ruc, doc_type, series, number = _expected_xml_identity(payload)
    filename = f"{ruc}-{doc_type}-{series}-{number}.pdf"
    return Path("storage") / "sunat" / "pdf" / ruc / doc_type / f"{series}-{number}" / filename


def _emission_pdf_preview(emission: FiscalEmission, payload: dict):
    from sqlalchemy.orm import object_session

    from plugins.ventas.facturacion.backend.services import document_preview

    try:
        db = object_session(emission)
    except Exception:  # noqa: BLE001 - unmapped unit doubles are not ORM instances
        db = None
    if db is not None and getattr(emission, "id", None) and getattr(emission, "tenant_id", None):
        try:
            return document_preview.emission_preview(
                db,
                tenant_id=emission.tenant_id,
                emission_id=emission.id,
            )
        except Exception as exc:  # noqa: BLE001 - fall back to immutable snapshot preview
            artifact_archive._log(
                "r2_emission_pdf_preview_fallback",
                emission_id=getattr(emission, "id", None),
                error_type=type(exc).__name__,
            )
    document = payload.get("document") if isinstance(payload.get("document"), dict) else {}
    document_type = getattr(emission, "document_type", None)
    if not document_type:
        document_type = "BOLETA" if str(document.get("type") or "").lower() == "boleta" else "FACTURA"
    from plugins.ventas.facturacion.backend.services.fiscal_qr import (
        digest_value_from_xml_path,
    )

    digest_value = digest_value_from_xml_path(
        getattr(emission, "xml_path", None), root=_PROJECT_ROOT
    )
    return document_preview.build_emission_preview(
        SimpleNamespace(
            document_series=document.get("serie") or getattr(emission, "document_series", None),
            document_number=document.get("number") or getattr(emission, "document_number", None),
            document_type=document_type,
            status=getattr(emission, "status", None) or "ACCEPTED",
            environment=getattr(emission, "environment", None) or payload.get("environment"),
            created_at=getattr(emission, "created_at", None),
            sunat_code=getattr(emission, "sunat_code", None),
            sunat_description=getattr(emission, "sunat_description", None),
            cdr_response_code=getattr(emission, "cdr_response_code", None),
            cdr_description=getattr(emission, "cdr_description", None),
        ),
        payload,
        digest_value=digest_value,
    )


def _ensure_emission_pdf(
    emission: FiscalEmission, payload: dict, *, force: bool = False
) -> None:
    ruc, _doc_type, series, number = _expected_xml_identity(payload)
    if not ruc or not series or not number:
        return
    existing_path = getattr(emission, "pdf_path", None)
    if existing_path and not force:
        candidate = (_PROJECT_ROOT / existing_path).resolve()
        storage_root = (_PROJECT_ROOT / "storage" / "sunat" / "pdf").resolve()
        if storage_root in candidate.parents and candidate.is_file():
            return
    from plugins.ventas.facturacion.backend.services.fiscal_pdf import (
        render_fiscal_document_pdf,
    )

    preview = _emission_pdf_preview(emission, payload)
    pdf = render_fiscal_document_pdf(preview)
    relative = _pdf_storage_path(payload)
    absolute = _PROJECT_ROOT / relative
    absolute.parent.mkdir(parents=True, exist_ok=True)
    if not absolute.exists() or absolute.read_bytes() != pdf:
        absolute.write_bytes(pdf)
    emission.pdf_path = str(relative)
    emission.pdf_hash = hashlib.sha256(pdf).hexdigest()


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
        _safe_enqueue_emission_artifacts(db, emission)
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

    if emission.status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
        try:
            _ensure_emission_pdf(emission, payload)
        except Exception as exc:  # noqa: BLE001 - PDF must not affect SUNAT outcome
            artifact_archive._log(
                "r2_emission_pdf_failed",
                emission_id=getattr(emission, "id", None),
                error_type=type(exc).__name__,
            )


def _safe_enqueue_emission_artifacts(db: Session, emission: FiscalEmission) -> None:
    try:
        artifact_archive.enqueue_emission_artifacts(db, emission, root=_PROJECT_ROOT)
    except Exception as exc:  # noqa: BLE001 - outbox must never block emission
        artifact_archive._log(
            "r2_archive_enqueue_failed",
            entity_id=getattr(emission, "id", None),
            error_type=type(exc).__name__,
        )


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


def emit_order(
    db: Session, *, tenant_id: str, order_id: str, payload: dict | None = None
) -> FiscalEmission:
    order = db.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.tenant_id == tenant_id)
    )
    if order is None:
        raise ValueError("Pedido no encontrado")
    _validate_can_emit(db, order=order)

    environment = configured_environment(db, tenant_id)
    if payload is None:
        payload = sales_mapper.map_order_to_adapter_payload(db, order=order)
    payload = {**payload, "environment": environment}
    issuer_ruc, total_amount = _public_lookup_fields(payload)

    emission = FiscalEmission(
        tenant_id=tenant_id,
        order_id=order.id,
        document_type=order.document_type,
        document_series=order.document_series or "",
        document_number=order.document_number or 0,
        status="SENDING",
        environment=environment,
        issuer_ruc=issuer_ruc,
        total_amount=total_amount,
        attempt_count=1,
        last_attempt_at=datetime.now(UTC),
        request_payload=sales_mapper.dumps(payload),
    )
    db.add(emission)
    db.flush()

    # The local immutable representation must exist before any external send.
    emission_items.materialize(db, emission=emission)

    try:
        result = _prepare_persist_send(db, emission, payload)
    except Exception as exc:  # noqa: BLE001
        emission.status = (
            "ERROR" if isinstance(exc, adapter_client.PreTransportEmissionError) else "UNKNOWN"
        )
        emission.sunat_error_message = str(exc)
        _enqueue_if_unknown(db, emission)
        _notify_change(db, emission)
        _commit_outcome(db)
        return emission

    _apply_adapter_result(emission, payload, result)
    _safe_enqueue_emission_artifacts(db, emission)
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
    legacy_cdr_code = str(getattr(emission, "cdr_response_code", "") or "").strip()
    if (
        emission.status == "ACCEPTED"
        and legacy_cdr_code.isdigit()
        and legacy_cdr_code != "0"
    ):
        # Legacy adapter responses stored rejected CDRs as ACCEPTED.
        emission.status = "REJECTED"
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
    except Exception as exc:  # noqa: BLE001
        emission.status = (
            "ERROR" if isinstance(exc, adapter_client.PreTransportEmissionError) else "UNKNOWN"
        )
        emission.sunat_error_message = str(exc)
        _enqueue_if_unknown(db, emission)
        _notify_change(db, emission)
        _commit_outcome(db)
        return emission

    _apply_adapter_result(emission, payload, result)
    _safe_enqueue_emission_artifacts(db, emission)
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
    if emission.status in ("ACCEPTED", "REJECTED"):
        _safe_enqueue_emission_artifacts(db, emission)
    _notify_change(db, emission)
    db.flush()
    return emission


def pretransport_retry_batch_size() -> int:
    raw = os.getenv(PRETRANSPORT_RETRY_BATCH_ENV)
    try:
        value = int(raw) if raw is not None else DEFAULT_PRETRANSPORT_RETRY_BATCH
    except ValueError:
        return DEFAULT_PRETRANSPORT_RETRY_BATCH
    return max(1, min(value, MAX_PRETRANSPORT_RETRY_BATCH))


def _pretransport_retry_candidates_statement(*, limit: int):
    return (
        select(FiscalEmission)
        .where(
            FiscalEmission.status == "ERROR",
            FiscalEmission.document_type.in_(EMITABLE_DOC_TYPES),
            FiscalEmission.attempt_count == 1,
            FiscalEmission.cdr_zip_path.is_(None),
            FiscalEmission.cdr_response_code.is_(None),
            FiscalEmission.sunat_error_message.is_not(None),
            or_(
                FiscalEmission.sunat_error_message.like(
                    f"%{_PRETRANSPORT_ERROR_MARKER}%"
                ),
                FiscalEmission.sunat_error_message.like(
                    f"{_PRETRANSPORT_ERROR_PREFIX}%"
                ),
            ),
        )
        .order_by(FiscalEmission.updated_at, FiscalEmission.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )


def retry_pre_transport_batch(db: Session, *, limit: int | None = None) -> dict[str, int]:
    """Retry ERROR emissions that failed before reaching SUNAT transport."""
    batch = pretransport_retry_batch_size() if limit is None else limit
    if batch < 1:
        return {"retried": 0, "failed": 0}

    candidates = [
        (emission.id, emission.tenant_id)
        for emission in db.scalars(
            _pretransport_retry_candidates_statement(limit=batch)
        )
    ]
    retried = 0
    failed = 0
    for emission_id, tenant_id in candidates:
        try:
            retry_emission(db, tenant_id=tenant_id, emission_id=emission_id)
            db.commit()
            retried += 1
        except Exception:  # noqa: BLE001 - one failure must not stop the batch
            db.rollback()
            failed += 1
    return {"retried": retried, "failed": failed}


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
