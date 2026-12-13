from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from plugins.gre.backend.errors import (
    GreAdapterTimeout,
    GreConflict,
    GreNotFound,
    GreNotReady,
)
from plugins.gre.backend.models import GreDocument, GreSeries
from plugins.gre.backend.services import adapter_client, artifacts, preflight
from plugins.fiscal_queue.backend.services import queue as fiscal_queue

SERIES_PATTERN = re.compile(r"^[TV][A-Z0-9]{3}$")
SENT_TRANSPORT_STATES = ("SENT", "TIMEOUT", "RECONCILING", "DELIVERED", "TRANSPORT_ERROR")
FINAL_TAX_STATES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED")
GRE31_INDICATORS = {
    "SUNAT_Envio_IndicadorTransbordoProgramado",
    "SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio",
    "SUNAT_Envio_IndicadorRetornoVehiculoVacio",
    "SUNAT_Envio_IndicadorTrasporteSubcontratado",
    "SUNAT_Envio_IndicadorPagadorFlete_Remitente",
    "SUNAT_Envio_IndicadorPagadorFlete_Subcontratador",
    "SUNAT_Envio_IndicadorPagadorFlete_Tercero",
    "SUNAT_Envio_IndicadorTrasladoTotal",
    "SUNAT_Envio_IndicadorTrasladoVehiculoM1L",
    "SUNAT_Envio_IndicadorVehiculoConductoresTransp",
}
PAYER_PREFIX = "SUNAT_Envio_IndicadorPagadorFlete_"
SUBCONTRACT_INDICATOR = "SUNAT_Envio_IndicadorTrasporteSubcontratado"
PAYER_THIRD_INDICATOR = "SUNAT_Envio_IndicadorPagadorFlete_Tercero"


class ConflictError(GreConflict):
    pass


def _canonical(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(data: dict) -> str:
    import hashlib

    return hashlib.sha256(_canonical(data).encode()).hexdigest()


def _normalized_request(request: dict) -> dict:
    return {key: value for key, value in request.items() if key != "emit" and value is not None}


def _validate_payload(request: dict) -> None:
    document_type = str(request.get("document_type") or "09")
    series = str(request.get("series") or "")
    if document_type not in ("09", "31"):
        raise ValueError("El tipo de guía debe ser 09 o 31")
    if SERIES_PATTERN.match(series) is None:
        raise ValueError("La serie GRE debe tener cuatro caracteres y empezar con T o V")
    if document_type == "09" and not series.startswith("T"):
        raise ValueError("El tipo 09 requiere una serie T###")
    if document_type == "31" and not series.startswith("V"):
        raise ValueError("El tipo 31 requiere una serie V###")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(request.get("issue_date") or "")):
        raise ValueError("La fecha de emisión GRE debe tener formato AAAA-MM-DD")
    recipient = request.get("recipient")
    if not isinstance(recipient, dict):
        raise ValueError("El destinatario GRE es obligatorio")
    for field in ("doc_type", "doc_number", "name"):
        if not str(recipient.get(field) or "").strip():
            raise ValueError(f"El destinatario requiere {field}")
    shipment = request.get("shipment")
    if not isinstance(shipment, dict):
        raise ValueError("El traslado GRE es obligatorio")
    for field in ("transfer_code", "transfer_mode", "transfer_date", "weight_total", "weight_unit", "departure", "arrival"):
        if shipment.get(field) in (None, ""):
            raise ValueError(f"El traslado requiere {field}")
    items = request.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("La guía requiere al menos un bien trasladado")

    if document_type == "31":
        _validate_transportista(request)


def _validate_transportista(request: dict) -> None:
    sender = request.get("sender")
    if not isinstance(sender, dict):
        raise ValueError("La guía 31 requiere remitente")
    for field in ("doc_type", "doc_number", "name"):
        if not str(sender.get(field) or "").strip():
            raise ValueError(f"El remitente requiere {field}")
    if str(sender.get("doc_type")) != "6" or re.match(
        r"^[0-9]{11}$", str(sender.get("doc_number") or "")
    ) is None:
        raise ValueError("El remitente requiere RUC schemeID=6 de 11 dígitos")

    subcontractor = request.get("subcontractor")
    if isinstance(subcontractor, dict) and (
        str(subcontractor.get("doc_type")) != "6"
        or re.match(r"^[0-9]{11}$", str(subcontractor.get("doc_number") or "")) is None
    ):
        raise ValueError("El subcontratador requiere RUC schemeID=6 de 11 dígitos")

    vehicle = request.get("vehicle")
    if not isinstance(vehicle, dict) or not str(vehicle.get("plate") or ""):
        raise ValueError("La guía 31 requiere la placa del vehículo principal")
    if re.match(r"^[A-Z0-9]{6,8}$", str(vehicle["plate"])) is None:
        raise ValueError("La placa del vehículo principal no es válida")
    if len(request.get("secondary_vehicles") or []) > 2:
        raise ValueError("La guía 31 admite como máximo dos vehículos secundarios")

    driver = request.get("driver")
    if not isinstance(driver, dict):
        raise ValueError("La guía 31 requiere un conductor principal")
    for field in ("doc_type", "doc_number", "first_name", "family_name", "license"):
        if not str(driver.get(field) or "").strip():
            raise ValueError(f"El conductor requiere {field}")
    if len(request.get("secondary_drivers") or []) > 2:
        raise ValueError("La guía 31 admite como máximo dos conductores secundarios")

    indicators = list((request.get("shipment") or {}).get("indicators") or [])
    if len(indicators) != len(set(indicators)):
        raise ValueError("No se permite repetir indicadores de traslado")
    if any(indicator not in GRE31_INDICATORS for indicator in indicators):
        raise ValueError("Indicador de traslado no permitido por el catálogo oficial")
    if sum(1 for indicator in indicators if indicator.startswith(PAYER_PREFIX)) > 1:
        raise ValueError("Solo se permite un indicador de pagador de flete")
    if SUBCONTRACT_INDICATOR in indicators and not isinstance(request.get("subcontractor"), dict):
        raise ValueError("El indicador de subcontratación exige subcontratador")
    if PAYER_THIRD_INDICATOR in indicators and not isinstance(request.get("payer"), dict):
        raise ValueError("El pagador del flete por tercero exige sus datos")

    for item in request.get("items") or []:
        if item.get("normalized_good") is True and re.match(r"^\d{10}$", str(item.get("tariff_code") or "")) is None:
            raise ValueError("El bien normalizado exige una partida arancelaria de 10 dígitos")


def _snapshot(request: dict, *, issuer_ruc: str, environment: str, number: int) -> dict:
    snapshot = {
        "environment": environment,
        "issuer_ruc": issuer_ruc,
        "issuer_name": request["issuer_name"],
        "document_type": request["document_type"],
        "series": request["series"],
        "number": number,
        "issue_date": request["issue_date"],
        "recipient": request["recipient"],
        "shipment": request["shipment"],
        "items": request["items"],
    }
    optional = (
        "note",
        "sender",
        "subcontractor",
        "payer",
        "carrier",
        "vehicle",
        "secondary_vehicles",
        "driver",
        "secondary_drivers",
        "related_documents",
        "annotation",
    )
    for key in optional:
        if request.get(key) not in (None, [], ""):
            snapshot[key] = request[key]
    return snapshot


def _find_by_idempotency(
    db: Session, *, tenant_id: str, environment: str, idempotency_key: str
) -> GreDocument | None:
    return db.scalar(
        select(GreDocument).where(
            GreDocument.tenant_id == tenant_id,
            GreDocument.environment == environment,
            GreDocument.idempotency_key == idempotency_key,
        )
    )


def _reserve_number(
    db: Session,
    *,
    tenant_id: str,
    issuer_ruc: str,
    environment: str,
    document_type: str,
    series: str,
    number: int | None = None,
) -> int:
    if number is None:
        statement = (
            update(GreSeries)
            .where(
                GreSeries.tenant_id == tenant_id,
                GreSeries.issuer_ruc == issuer_ruc,
                GreSeries.environment == environment,
                GreSeries.document_type == document_type,
                GreSeries.series == series,
                GreSeries.enabled.is_(True),
            )
            .values(next_number=GreSeries.next_number + 1)
            .returning(GreSeries.next_number - 1)
        )
        reserved = db.execute(statement).scalar_one_or_none()
        if reserved is None:
            raise ValueError("Serie GRE habilitada no encontrada")
        return int(reserved)

    # Explicit correlative: honour the caller's number, advance the series
    # monotonically, and never hand the same identity to another caller.
    if number < 1:
        raise GreConflict(
            "El correlativo GRE debe ser mayor que cero.",
            code="INVALID_NUMBER",
        )
    row = db.scalar(
        select(GreSeries)
        .where(
            GreSeries.tenant_id == tenant_id,
            GreSeries.issuer_ruc == issuer_ruc,
            GreSeries.environment == environment,
            GreSeries.document_type == document_type,
            GreSeries.series == series,
            GreSeries.enabled.is_(True),
        )
        .with_for_update()
    )
    if row is None:
        raise GreConflict(
            "Serie GRE habilitada no encontrada", code="SERIES_NOT_FOUND"
        )
    already_used = db.scalar(
        select(GreDocument.id).where(
            GreDocument.tenant_id == tenant_id,
            GreDocument.environment == environment,
            GreDocument.issuer_ruc == issuer_ruc,
            GreDocument.document_type == document_type,
            GreDocument.series == series,
            GreDocument.number == number,
        )
    )
    if already_used is not None:
        raise GreConflict(
            f"El correlativo {series}-{number} ya fue utilizado por otra identidad.",
            code="NUMBER_ALREADY_USED",
        )
    if row.next_number <= number:
        row.next_number = number + 1
        db.flush()
    return int(number)


def _persist_artifacts(document: GreDocument, result: dict) -> None:
    if result.get("xml_base64"):
        document.xml_path, document.xml_hash = artifacts.store(document, "xml", str(result["xml_base64"]))
    if result.get("zip_base64"):
        document.zip_path, document.zip_hash = artifacts.store(document, "zip", str(result["zip_base64"]))
    if result.get("cdr_zip_base64"):
        document.cdr_path, document.cdr_hash = artifacts.store(document, "cdr", str(result["cdr_zip_base64"]))


def _apply_emit_result(db: Session, document: GreDocument, result: dict) -> None:
    _persist_artifacts(document, result)
    document.response_json = _canonical(result)
    document.ticket = str(result["ticket"]) if result.get("ticket") else None
    if result.get("success") is True and document.ticket:
        document.transport_status = "SENT"
        document.tax_status = "PENDING"
        # The job is part of the same transaction that persists the ticket.
        fiscal_queue.enqueue_gre_ticket(db, document)
        return
    if result.get("timeout") is True:
        document.transport_status = "TIMEOUT"
        document.tax_status = "PENDING"
        return
    if result.get("ambiguous") is True:
        document.transport_status = "RECONCILING"
        document.tax_status = "UNKNOWN"
        return
    document.transport_status = "TRANSPORT_ERROR"
    document.tax_status = "PENDING"


def _emit(db: Session, document: GreDocument) -> None:
    document.doc_status = "ISSUED"
    document.transport_status = "SENDING"
    document.attempt_count += 1
    document.last_attempt_at = datetime.now(UTC)
    db.flush()
    try:
        result = adapter_client.emit_despatch(
            json.loads(document.snapshot_json), tenant_id=document.tenant_id
        )
    except GreAdapterTimeout as exc:
        document.transport_status = "TIMEOUT"
        document.tax_status = "PENDING"
        document.response_json = _canonical({"timeout": True, "code": exc.code})
        db.flush()
        return
    except Exception as exc:  # noqa: BLE001 - never treat transport failure as rejection
        document.transport_status = "TRANSPORT_ERROR"
        document.tax_status = "PENDING"
        document.response_json = _canonical({"transport_error": str(exc)})
        db.flush()
        return
    _apply_emit_result(db, document, result)
    db.flush()


def create_document(
    db: Session,
    *,
    tenant_id: str,
    idempotency_key: str,
    request: dict,
    emit: bool = False,
    number: int | None = None,
    preflight_client: Any | None = None,
) -> GreDocument:
    from plugins.configuracion.backend.fiscal_environment import resolve_fiscal_environment
    env = resolve_fiscal_environment(db, tenant_id)
    requested_env = str(request.get("environment") or env).upper()
    if requested_env != env:
        raise GreConflict("El entorno solicitado contradice Configuración.", code="ENVIRONMENT_MISMATCH")
    request = {**request, "environment": env}
    document_type = str(request.get("document_type") or "09")

    normalized = _normalized_request(request)
    digest = _digest(normalized)

    existing = _find_by_idempotency(
        db, tenant_id=tenant_id, environment=env, idempotency_key=idempotency_key
    )
    if existing is not None:
        if existing.payload_hash != digest:
            raise GreConflict(
                "Idempotency-Key ya fue usada con otro payload.", code="IDEMPOTENCY_CONFLICT"
            )
        if emit:
            emit_document(
                db,
                tenant_id=tenant_id,
                document_id=existing.id,
                preflight_client=preflight_client,
            )
        return existing

    _validate_payload(normalized)
    if emit and env in {"PRODUCTION", "SUNAT_PRODUCTION"}:
        raise GreNotReady(
            "La emisión GRE contra producción no está habilitada en este corte.",
            code="GRE_PRODUCTION_NOT_READY",
        )

    ruc, env = preflight.require_ready(
        db, tenant_id=tenant_id, environment_value=env, client=preflight_client
    )

    existing = _find_by_idempotency(
        db, tenant_id=tenant_id, environment=env, idempotency_key=idempotency_key
    )
    if existing is not None:
        if existing.payload_hash != digest:
            raise GreConflict(
                "Idempotency-Key ya fue usada con otro payload.", code="IDEMPOTENCY_CONFLICT"
            )
        return existing

    reserved_number = _reserve_number(
        db,
        tenant_id=tenant_id,
        issuer_ruc=ruc,
        environment=env,
        document_type=document_type,
        series=str(normalized["series"]),
        number=number,
    )
    snapshot = _snapshot(
        normalized, issuer_ruc=ruc, environment=env, number=reserved_number
    )

    document = GreDocument(
        tenant_id=tenant_id,
        environment=env,
        issuer_ruc=ruc,
        document_type=document_type,
        series=str(normalized["series"]),
        number=reserved_number,
        doc_status="DRAFT",
        transport_status="PENDING",
        tax_status="PENDING",
        idempotency_key=idempotency_key,
        snapshot_json=_canonical(snapshot),
        payload_hash=digest,
    )
    db.add(document)
    db.flush()

    if emit:
        _emit(db, document)
    return document


def get_document(db: Session, *, tenant_id: str, document_id: str) -> GreDocument | None:
    return db.scalar(
        select(GreDocument).where(
            GreDocument.id == document_id,
            GreDocument.tenant_id == tenant_id,
        )
    )


def list_documents(
    db: Session,
    *,
    tenant_id: str,
    environment: str | None = None,
    document_type: str | None = None,
    transport_status: str | None = None,
    tax_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[GreDocument]:
    statement = select(GreDocument).where(GreDocument.tenant_id == tenant_id)
    if environment:
        statement = statement.where(GreDocument.environment == preflight.environment(environment))
    if document_type:
        statement = statement.where(GreDocument.document_type == document_type)
    if transport_status:
        statement = statement.where(GreDocument.transport_status == transport_status)
    if tax_status:
        statement = statement.where(GreDocument.tax_status == tax_status)
    statement = (
        statement.order_by(GreDocument.created_at.desc()).limit(limit).offset(offset)
    )
    return list(db.scalars(statement))


def emit_document(
    db: Session,
    *,
    tenant_id: str,
    document_id: str,
    preflight_client: Any | None = None,
) -> GreDocument:
    document = get_document(db, tenant_id=tenant_id, document_id=document_id)
    if document is None:
        raise GreNotFound("Guía GRE no encontrada", code="DOCUMENT_NOT_FOUND")
    if document.doc_status == "ISSUED" and document.transport_status in SENT_TRANSPORT_STATES:
        return document
    if document.transport_status != "PENDING":
        raise GreConflict(
            "La guía no está en estado PENDING; no se reenvía.", code="DOCUMENT_NOT_EMITTABLE"
        )
    if document.environment in {"PRODUCTION", "SUNAT_PRODUCTION"}:
        raise GreNotReady(
            "La emisión GRE contra producción no está habilitada en este corte.",
            code="GRE_PRODUCTION_NOT_READY",
        )

    ruc, _ = preflight.require_ready(
        db, tenant_id=tenant_id, environment_value=document.environment, client=preflight_client
    )
    if ruc != document.issuer_ruc:
        raise GreConflict(
            "El RUC del documento no coincide con el certificado del tenant.",
            code="ISSUER_IDENTITY_MISMATCH",
        )

    _emit(db, document)
    return document


def is_resendable(document: GreDocument) -> bool:
    """Only rejected guides and transport failures can be re-sent manually."""
    return (
        document.tax_status == "REJECTED"
        and document.transport_status == "DELIVERED"
    ) or document.transport_status == "TRANSPORT_ERROR"


def _resend_conflict_message(document: GreDocument) -> str:
    if document.doc_status == "DRAFT" or document.transport_status == "PENDING":
        return "La guía aún es un borrador; usa Emitir en lugar de Reenviar."
    if document.transport_status in ("TIMEOUT", "RECONCILING") or document.tax_status == "UNKNOWN":
        return "La guía está en un estado incierto; usa Conciliar en lugar de Reenviar."
    if document.transport_status == "SENT" or document.tax_status == "PENDING":
        return "La guía tiene un envío pendiente; usa Conciliar en lugar de Reenviar."
    if document.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"):
        return "La guía ya fue aceptada por SUNAT; no es reenviable."
    return "La guía no es reenviable en su estado actual."


def resend_document(
    db: Session,
    *,
    tenant_id: str,
    document_id: str,
    preflight_client: Any | None = None,
) -> GreDocument:
    """Re-send a rejected or transport-failed guide with the persisted snapshot.

    The identity, series, correlative and snapshot are preserved. Previous
    ticket/CDR data is cleared so the new attempt overwrites the result.
    """
    document = get_document(db, tenant_id=tenant_id, document_id=document_id)
    if document is None:
        raise GreNotFound("Guía GRE no encontrada", code="DOCUMENT_NOT_FOUND")
    if document.environment in {"PRODUCTION", "SUNAT_PRODUCTION"}:
        raise GreNotReady(
            "La emisión GRE contra producción no está habilitada en este corte.",
            code="GRE_PRODUCTION_NOT_READY",
        )
    if not is_resendable(document):
        raise GreConflict(
            _resend_conflict_message(document), code="DOCUMENT_NOT_RESENDABLE"
        )

    ruc, _ = preflight.require_ready(
        db, tenant_id=tenant_id, environment_value=document.environment, client=preflight_client
    )
    if ruc != document.issuer_ruc:
        raise GreConflict(
            "El RUC del documento no coincide con el certificado del tenant.",
            code="ISSUER_IDENTITY_MISMATCH",
        )

    document.ticket = None
    document.cdr_code = None
    document.cdr_description = None
    document.cdr_observations_json = None
    document.response_json = None
    document.tax_status = "PENDING"
    document.transport_status = "PENDING"
    document.doc_status = "ISSUED"
    _emit(db, document)
    return document


def _apply_status_result(document: GreDocument, result: dict) -> None:
    _persist_artifacts(document, result)
    document.response_json = _canonical(result)
    code = str(result.get("code") or "")
    if code in ("0", "99"):
        document.cdr_code = code
    document.cdr_description = result.get("description") or document.cdr_description
    observations = result.get("observations") or []
    if isinstance(observations, list) and observations:
        document.cdr_observations_json = _canonical({"observations": observations})
    if code == "0":
        document.transport_status = "DELIVERED"
        document.tax_status = (
            "ACCEPTED_WITH_OBSERVATIONS" if observations else "ACCEPTED"
        )
    elif code == "99":
        document.transport_status = "DELIVERED"
        document.tax_status = "REJECTED"
    elif code == "98":
        document.transport_status = "SENT"
        document.tax_status = "PENDING"
    else:
        document.transport_status = "RECONCILING"
        document.tax_status = "UNKNOWN"


def reconcile_document(db: Session, *, tenant_id: str, document_id: str) -> GreDocument:
    document = get_document(db, tenant_id=tenant_id, document_id=document_id)
    if document is None:
        raise GreNotFound("Guía GRE no encontrada", code="DOCUMENT_NOT_FOUND")
    if document.tax_status in FINAL_TAX_STATES:
        return document
    if not document.ticket:
        raise GreConflict(
            "La guía no tiene ticket SUNAT para conciliar.", code="TICKET_NOT_AVAILABLE"
        )

    try:
        result = adapter_client.despatch_status(
            {
                "environment": document.environment,
                "issuer_ruc": document.issuer_ruc,
                "ticket": document.ticket,
            },
            tenant_id=document.tenant_id,
        )
    except GreAdapterTimeout:
        document.transport_status = "RECONCILING"
        document.tax_status = "UNKNOWN"
        db.flush()
        return document
    except Exception:  # noqa: BLE001 - consultation failure never re-sends
        document.transport_status = "RECONCILING"
        document.tax_status = "UNKNOWN"
        db.flush()
        return document

    _apply_status_result(document, result)
    db.flush()
    return document


def artifact(document: GreDocument, kind: str) -> tuple[str, str, bytes] | None:
    return artifacts.read(document, kind)
