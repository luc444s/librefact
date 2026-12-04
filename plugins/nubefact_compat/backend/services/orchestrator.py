from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from plugins.nubefact_compat.backend.models import NubefactRequest
from plugins.nubefact_compat.backend.services import adapter_client, mapper
from plugins.nubefact_compat.backend.services.contract import TYPE_CODES, canonical, digest


class CompatibilityConflict(ValueError):
    pass


def _query(db: Session, integration, data: dict, *, lock: bool = False):
    statement = select(NubefactRequest).where(
        NubefactRequest.tenant_id == integration.tenant_id,
        NubefactRequest.environment == integration.environment,
        NubefactRequest.issuer_ruc == integration.issuer_ruc,
        NubefactRequest.sunat_type == TYPE_CODES[data["tipo_de_comprobante"]],
        NubefactRequest.series == data["serie"],
        NubefactRequest.number == data["numero"],
    )
    return db.scalar(statement.with_for_update() if lock else statement)


def _base(data: dict, *, status: str = "PENDING") -> dict:
    accepted = status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
    descriptions = {"PENDING": "Pendiente de respuesta de SUNAT", "UNKNOWN": "Estado SUNAT desconocido; consultar sin reenviar", "REJECTED": "Rechazado por SUNAT"}
    return {
        "tipo_de_comprobante": data["tipo_de_comprobante"], "serie": data["serie"], "numero": data["numero"],
        "enlace": "", "enlace_del_pdf": "", "enlace_del_xml": "", "enlace_del_cdr": "",
        "aceptada_por_sunat": accepted, "sunat_description": descriptions.get(status, "Aceptado por SUNAT"),
        "sunat_note": None, "sunat_responsecode": "0" if accepted else None, "sunat_soap_error": "", "anulado": False,
        "cadena_para_codigo_qr": None, "codigo_hash": None,
        "pdf_zip_base64": None, "xml_zip_base64": None, "cdr_zip_base64": None,
    }


def _reserve(db: Session, integration, data: dict) -> tuple[NubefactRequest, bool]:
    # Serialize the complete reservation/transport transaction per fiscal
    # identity.  A unique constraint alone only detects the loser after both
    # callers may already have opened transport.
    bind = db.get_bind() if db is not None else None
    if bind is not None and bind.dialect.name == "postgresql":
        identity = ":".join((str(integration.tenant_id), integration.environment,
            integration.issuer_ruc, TYPE_CODES[data["tipo_de_comprobante"]],
            data["serie"], str(data["numero"])))
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:identity))"), {"identity": identity})
    payload_hash = digest(data)
    existing = _query(db, integration, data, lock=True)
    if existing:
        if existing.payload_hash != payload_hash:
            raise CompatibilityConflict("La identidad fiscal ya fue reservada con otro contenido")
        return existing, False
    response = _base(data)
    record = NubefactRequest(tenant_id=integration.tenant_id, environment=integration.environment,
        issuer_ruc=integration.issuer_ruc, operation=data["operacion"], sunat_type=TYPE_CODES[data["tipo_de_comprobante"]],
        series=data["serie"], number=data["numero"], payload_hash=payload_hash, payload_json=canonical(data),
        response_json=canonical(response), domain_kind="GRE" if data["tipo_de_comprobante"] in (7, 8) else "FISCAL_DOCUMENT")
    db.add(record)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        winner = _query(db, integration, data, lock=True)
        if winner and winner.payload_hash == payload_hash:
            return winner, False
        raise CompatibilityConflict("La identidad fiscal ya fue reservada") from exc
    return record, True


def _response(data: dict, result: dict, status: str) -> dict:
    response = _base(data, status=status)
    response.update({
        "sunat_description": result.get("cdr_description") or result.get("sunat_description") or response["sunat_description"],
        "sunat_note": result.get("cdr_notes") or None,
        "sunat_responsecode": result.get("cdr_code") if status != "UNKNOWN" else None,
        "sunat_soap_error": "" if not result.get("errors") else canonical(result["errors"]),
        "cdr_zip_base64": result.get("cdr_zip_base64"),
        "xml_zip_base64": result.get("xml_zip_base64") or result.get("xml_base64"),
        "pdf_zip_base64": result.get("pdf_zip_base64"),
        "cadena_para_codigo_qr": result.get("cadena_para_codigo_qr") or result.get("qr"),
        "codigo_hash": result.get("codigo_hash") or result.get("hash"),
        "enlace": result.get("enlace") or "",
        "enlace_del_pdf": result.get("enlace_del_pdf") or "",
        "enlace_del_xml": result.get("enlace_del_xml") or "",
        "enlace_del_cdr": result.get("enlace_del_cdr") or "",
    })
    return response


def _apply(record: NubefactRequest, data: dict, result: dict) -> dict:
    adapter_status = str(result.get("status") or "").lower()
    if result.get("success") is True and str(result.get("cdr_code")) == "0":
        status = "ACCEPTED_WITH_OBSERVATIONS" if result.get("cdr_notes") else "ACCEPTED"
        record.transport_status = "DELIVERED"
    elif adapter_status == "rejected" or result.get("cdr_code") not in (None, "", "0"):
        status = "REJECTED"
        record.transport_status = "DELIVERED"
    else:
        status = "UNKNOWN"
        record.transport_status = "AMBIGUOUS"
    response = _response(data, result, status)
    record.tax_status = status
    record.adapter_response_json = canonical(result)
    record.xml_base64 = result.get("xml_base64")
    record.cdr_zip_base64 = result.get("cdr_zip_base64")
    record.cdr_code = result.get("cdr_code")
    record.cdr_description = result.get("cdr_description")
    record.response_json = canonical(response)
    return response


def _emit(db: Session, integration, data: dict) -> dict:
    record, created = _reserve(db, integration, data)
    if not created:
        return json.loads(record.response_json)
    payload = mapper.to_adapter(data, integration.issuer_ruc)
    record.adapter_payload_json = canonical(payload)
    record.transport_status = "SENDING"
    db.flush()
    try:
        return _apply(record, data, adapter_client.emit(payload))
    except adapter_client.PreTransportError as exc:
        record.transport_status = "PRE_TRANSPORT_FAILED"
        record.tax_status = "PENDING"
        response = _base(data, status="PENDING")
        response["sunat_description"] = "No se abrió transporte hacia SUNAT"
        record.response_json = canonical(response)
        return response
    except adapter_client.AmbiguousTransportError:
        record.transport_status = "AMBIGUOUS"
        record.tax_status = "UNKNOWN"
        response = _base(data, status="UNKNOWN")
        record.response_json = canonical(response)
        from plugins.fiscal_queue.backend.services.queue import enqueue_external_document_reconciliation
        enqueue_external_document_reconciliation(db, record)
        return response


def _consult(record: NubefactRequest, data: dict) -> dict:
    if record.tax_status != "UNKNOWN" or not record.adapter_payload_json:
        return json.loads(record.response_json)
    try:
        return _apply(record, data, adapter_client.status(json.loads(record.adapter_payload_json)))
    except (adapter_client.PreTransportError, adapter_client.AmbiguousTransportError):
        # Consultation is the only recovery action.  In particular, an
        # inconclusive status lookup must never fall through to emission.
        return json.loads(record.response_json)


def _gre(db: Session, integration, data: dict) -> dict:
    from plugins.gre.backend.services import documents
    record, created = _reserve(db, integration, data)
    if not created:
        return json.loads(record.response_json)
    request = mapper.to_gre(data, integration.issuer_ruc, integration.environment)
    requested_number = data["numero"]
    document = documents.create_document(db, tenant_id=integration.tenant_id,
        idempotency_key=f"nubefact:{record.id}", request=request, emit=False)
    if document.number != requested_number:
        raise CompatibilityConflict("El correlativo GRE no coincide con la serie fiscal configurada")
    document = documents.emit_document(db, tenant_id=integration.tenant_id, document_id=document.id)
    record.domain_id = document.id
    record.transport_status = document.transport_status
    record.tax_status = document.tax_status
    response = _base(data, status=document.tax_status)
    response.update({"sunat_description": "Guía enviada; consulte el estado posteriormente" if document.ticket else
                     ("Estado GRE desconocido; consultar sin reenviar" if document.tax_status == "UNKNOWN" else "Guía pendiente de envío a SUNAT"),
                     "sunat_ticket_numero": document.ticket or "", "sunat_responsecode": document.cdr_code})
    record.response_json = canonical(response)
    return response


def _consult_gre(db: Session, integration, record: NubefactRequest, data: dict) -> dict:
    from plugins.gre.backend.services import artifacts, documents
    if record.domain_kind != "GRE" or not record.domain_id:
        raise LookupError("Guía no encontrada")
    document = documents.get_document(
        db, tenant_id=integration.tenant_id, document_id=record.domain_id
    )
    if document is None:
        raise LookupError("Guía no encontrada")
    if document.ticket and document.tax_status not in documents.FINAL_TAX_STATES:
        try:
            document = documents.reconcile_document(
                db, tenant_id=integration.tenant_id, document_id=document.id
            )
        except Exception:  # noqa: BLE001 - consultation never re-sends
            pass  # keep the last known PENDING/UNKNOWN state
    response = _base(data, status=document.tax_status)
    observations = None
    if document.cdr_observations_json:
        try:
            items = json.loads(document.cdr_observations_json).get("observations") or []
            observations = "\n".join(str(item) for item in items) or None
        except (TypeError, ValueError):
            observations = None
    xml_zip = artifacts.read(document, "zip")
    cdr_zip = artifacts.read(document, "cdr")
    response.update({
        "sunat_description": document.cdr_description or response["sunat_description"],
        "sunat_note": observations,
        "sunat_responsecode": document.cdr_code if document.tax_status in documents.FINAL_TAX_STATES else None,
        "sunat_soap_error": "",
        "sunat_ticket_numero": document.ticket or "",
        "xml_zip_base64": base64.b64encode(xml_zip[2]).decode("ascii") if xml_zip else None,
        "cdr_zip_base64": base64.b64encode(cdr_zip[2]).decode("ascii") if cdr_zip else None,
        "pdf_zip_base64": None,
    })
    return response


def _annulment_response(data: dict, item) -> dict:
    status = item.tax_status
    response = _base(data, status=status)
    descriptions = {"PENDING": "Anulación pendiente de respuesta de SUNAT",
                    "UNKNOWN": "Estado de anulación desconocido; consultar sin reenviar"}
    response.update({"sunat_ticket_numero": item.ticket or "", "sunat_description": item.cdr_description or descriptions.get(status, response["sunat_description"]),
                     "sunat_responsecode": item.cdr_code if status != "UNKNOWN" else None,
                     "cdr_zip_base64": item.cdr_zip_base64, "anulado": status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")})
    return response


def _annul(db: Session, integration, record: NubefactRequest, data: dict) -> dict:
    from plugins.fiscal_annulments.backend.errors import AnnulmentConflict
    from plugins.fiscal_annulments.backend.services import annulments
    if record.sunat_type in ("09", "31"):
        raise CompatibilityConflict("La anulación de GRE no está disponible por API")
    if record.tax_status not in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"):
        raise CompatibilityConflict("Solo se anulan comprobantes aceptados por SUNAT")
    source = json.loads(record.adapter_payload_json or "{}")
    try:
        item = annulments.create_external(db, tenant_id=integration.tenant_id,
            external_document_id=record.id, issuer_ruc=integration.issuer_ruc,
            environment=integration.environment, document_type=record.sunat_type,
            series=record.series, number=record.number,
            issued_at=datetime.strptime(data.get("fecha_de_emision") or json.loads(record.payload_json)["fecha_de_emision"], "%d-%m-%Y").replace(tzinfo=UTC),
            snapshot=source, reason=str(data.get("motivo") or data.get("observaciones") or "ANULACION"),
            reason_code=str(data.get("codigo_de_motivo") or "01"))
        item = annulments.transmit(db, item)
    except AnnulmentConflict as exc:
        raise CompatibilityConflict(str(exc)) from exc
    record.operation = "generar_anulacion"; record.domain_kind = "FISCAL_ANNULMENT"; record.domain_id = item.id
    response = _annulment_response(data, item); record.response_json = canonical(response)
    return response


def _consult_annulment(db: Session, integration, record: NubefactRequest, data: dict) -> dict:
    from plugins.fiscal_annulments.backend.services import annulments
    if record.domain_kind != "FISCAL_ANNULMENT" or not record.domain_id:
        raise LookupError("Anulación no encontrada")
    item = annulments.get(db, tenant_id=integration.tenant_id, annulment_id=record.domain_id)
    if item is None: raise LookupError("Anulación no encontrada")
    if item.ticket and item.tax_status not in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
        try: item = annulments.reconcile(db, tenant_id=integration.tenant_id, annulment_id=item.id)
        except Exception: pass  # consultation failure remains pending/unknown; never resend
    response = _annulment_response(data, item); record.response_json = canonical(response)
    return response


def execute(db: Session, integration, data: dict) -> dict:
    operation = data["operacion"]
    if operation == "generar_comprobante":
        return _emit(db, integration, data)
    if operation == "generar_guia":
        return _gre(db, integration, data)
    if operation == "consultar_guia":
        record = _query(db, integration, data)
        if record is None:
            raise LookupError("Guía no encontrada")
        return _consult_gre(db, integration, record, data)
    record = _query(db, integration, data, lock=operation == "generar_anulacion")
    if record is None:
        raise LookupError("Comprobante no encontrado")
    response = _consult(record, data) if operation == "consultar_comprobante" else json.loads(record.response_json)
    if operation == "generar_anulacion":
        return _annul(db, integration, record, data)
    if operation == "consultar_anulacion":
        return _consult_annulment(db, integration, record, data)
    return response
