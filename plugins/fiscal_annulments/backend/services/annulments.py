from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from plugins.fiscal_annulments.backend.errors import AnnulmentConflict, AnnulmentNotFound
from plugins.fiscal_annulments.backend.models import FiscalAnnulment
from plugins.ventas.facturacion.backend.models import FiscalEmission

ACCEPTED = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
RA_TYPES = {"01", "07", "08"}


def _canonical(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sunat_type(emission: FiscalEmission) -> str:
    return {"FACTURA": "01", "BOLETA": "03", "NOTA_CREDITO": "07", "NOTA_DEBITO": "08"}.get(emission.document_type, emission.document_type)


def _snapshot(emission: FiscalEmission, source: dict) -> dict:
    issuer = source.get("issuer") or {}
    return {"id": emission.id, "type": _sunat_type(emission), "series": emission.document_series, "number": emission.document_number,
            "issued_at": emission.created_at.isoformat(), "environment": emission.environment,
            "issuer": {"ruc": issuer.get("ruc"), "legal_name": issuer.get("legal_name"), "trade_name": issuer.get("trade_name")},
            "customer": source.get("customer") or {}, "totals": source.get("totals") or {}}


def create(db: Session, *, tenant_id: str, idempotency_key: str, original_document_id: str,
           reason: str, reason_code: str = "01", correlation_id: str | None = None) -> FiscalAnnulment:
    reason = reason.strip()
    if not reason:
        raise AnnulmentConflict("El motivo no puede estar vacío")
    emission = db.scalar(select(FiscalEmission).where(FiscalEmission.id == original_document_id, FiscalEmission.tenant_id == tenant_id).with_for_update())
    if emission is None:
        raise AnnulmentNotFound("Comprobante fiscal no encontrado")
    payload = json.loads(emission.request_payload or "{}")
    issuer_ruc = str((payload.get("issuer") or {}).get("ruc") or "")
    if len(issuer_ruc) != 11 or not issuer_ruc.isdigit() or emission.environment not in ("BETA", "PRODUCTION"):
        raise AnnulmentConflict("Identidad fiscal del original incompleta")
    request = {"original_document_id": original_document_id, "reason": reason, "reason_code": reason_code}
    request_hash = hashlib.sha256(_canonical(request).encode()).hexdigest()
    existing = db.scalar(select(FiscalAnnulment).where(FiscalAnnulment.tenant_id == tenant_id, FiscalAnnulment.environment == emission.environment,
                                                       FiscalAnnulment.idempotency_key == idempotency_key))
    if existing:
        if existing.request_hash != request_hash:
            raise AnnulmentConflict("Idempotency-Key reutilizada con otro payload")
        return existing
    if emission.status not in ACCEPTED:
        raise AnnulmentConflict("Solo se anulan comprobantes aceptados por SUNAT")
    doc_type = _sunat_type(emission)
    if doc_type != "03" and doc_type not in RA_TYPES:
        raise AnnulmentConflict("Tipo documental no respaldado por la matriz normativa")
    active = db.scalar(select(FiscalAnnulment.id).where(FiscalAnnulment.tenant_id == tenant_id,
        FiscalAnnulment.original_document_id == emission.id, FiscalAnnulment.tax_status.in_(("PENDING", "UNKNOWN", "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"))))
    if active:
        raise AnnulmentConflict("El comprobante ya está reservado por una anulación")
    now_pe = datetime.now(ZoneInfo("America/Lima")); generation_date = now_pe.date()
    communication_type = "RC" if doc_type == "03" else "RA"
    # The conservative, versioned MVP window is seven calendar days. Anything
    # not demonstrated by this matrix is rejected rather than guessed.
    issued_pe = emission.created_at.astimezone(ZoneInfo("America/Lima"))
    if (generation_date - issued_pe.date()).days > 7:
        raise AnnulmentConflict("Comprobante fuera del plazo normativo configurado")
    sequence_scope = (
        f"{tenant_id}:{issuer_ruc}:{emission.environment}:"
        f"{communication_type}:{generation_date.isoformat()}"
    )
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
            {"scope": sequence_scope},
        )
    sequence = (db.scalar(select(func.coalesce(func.max(FiscalAnnulment.sequence), 0)).where(
        FiscalAnnulment.tenant_id == tenant_id, FiscalAnnulment.issuer_ruc == issuer_ruc,
        FiscalAnnulment.environment == emission.environment, FiscalAnnulment.communication_type == communication_type,
        FiscalAnnulment.generation_date == generation_date)) or 0) + 1
    snapshot = _snapshot(emission, payload)
    item = FiscalAnnulment(tenant_id=tenant_id, original_document_id=emission.id, issuer_ruc=issuer_ruc,
        environment=emission.environment, communication_type=communication_type, generation_date=generation_date,
        sequence=sequence, identifier=f"{communication_type}-{generation_date:%Y%m%d}-{sequence:03d}",
        original_document_type=doc_type, original_series=emission.document_series, original_number=emission.document_number,
        original_issued_at=emission.created_at, original_snapshot_hash=hashlib.sha256(_canonical(snapshot).encode()).hexdigest(), original_snapshot_json=_canonical(snapshot),
        reason_code=reason_code, reason=reason, idempotency_key=idempotency_key, request_hash=request_hash,
        correlation_id=correlation_id or str(__import__("uuid").uuid4()))
    db.add(item); db.flush()
    return item


def adapter_payload(item: FiscalAnnulment) -> dict:
    snapshot = json.loads(item.original_snapshot_json)
    issuer = snapshot["issuer"]
    if not issuer.get("ruc") or not issuer.get("legal_name"):
        raise AnnulmentConflict("Snapshot emisor incompleto")
    customer = snapshot.get("customer") or {}
    return {"tenant_id": item.tenant_id, "environment": item.environment, "communication_type": item.communication_type,
        "generation_date": item.generation_date.isoformat(), "sequence": item.sequence, "reason": item.reason,
        "issuer": issuer, "original": {"type": item.original_document_type, "series": item.original_series,
        "number": item.original_number, "issued_at": item.original_issued_at.isoformat()},
        "customer": {"type": customer.get("document_type", "1"), "number": customer.get("document_number", "00000000")},
        "amounts": snapshot.get("totals") or {}}


def create_and_transmit(db: Session, **kwargs) -> FiscalAnnulment:
    from plugins.fiscal_annulments.backend.services import adapter_client
    item = create(db, **kwargs)
    if item.transport_status != "PENDING":
        return item
    payload = adapter_payload(item)
    prepared = adapter_client.prepare(payload, tenant_id=item.tenant_id)
    apply_prepared(item, str(prepared["signed_xml_base64"]), str(prepared["xml_sha256"]))
    db.flush(); db.commit()  # durable signed bytes strictly precede transport
    item = get(db, tenant_id=item.tenant_id, annulment_id=item.id, lock=True)
    if item is None or item.transport_status != "PREPARED":
        raise AnnulmentConflict("La anulación no está preparada para envío")
    item.transport_status = "SENDING"; db.commit()
    from plugins.fiscal_annulments.backend.services import events

    try:
        response = adapter_client.send(payload, item.signed_xml_base64 or "", item.xml_hash or "", tenant_id=item.tenant_id)
    except adapter_client.PreTransportError:
        item = get(db, tenant_id=kwargs["tenant_id"], annulment_id=item.id, lock=True); item.transport_status = "ERROR"
        events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status)
        db.commit(); raise
    except adapter_client.AmbiguousTransportError as exc:
        item = get(db, tenant_id=kwargs["tenant_id"], annulment_id=item.id, lock=True); item.transport_status = "TIMEOUT"; item.tax_status = "UNKNOWN"; item.response_json = _canonical({"transport_error": str(exc)})
        events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status)
        db.commit(); return item
    item = get(db, tenant_id=kwargs["tenant_id"], annulment_id=item.id, lock=True)
    apply_submission(db, item, response)
    events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status)
    db.commit(); return item


def create_external(db: Session, *, tenant_id: str, external_document_id: str,
                    issuer_ruc: str, environment: str, document_type: str,
                    series: str, number: int, issued_at: datetime, snapshot: dict,
                    reason: str, reason_code: str = "01") -> FiscalAnnulment:
    """Reserve RA/RC for an independent fiscal aggregate (never an ERP sale)."""
    if document_type not in RA_TYPES | {"03"}:
        raise AnnulmentConflict("No se permite anular este tipo documental")
    reason = reason.strip()
    if not reason:
        raise AnnulmentConflict("El motivo no puede estar vacío")
    existing = db.scalar(select(FiscalAnnulment).where(
        FiscalAnnulment.tenant_id == tenant_id,
        FiscalAnnulment.external_document_id == external_document_id,
        FiscalAnnulment.tax_status.in_(("PENDING", "UNKNOWN", "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"))))
    if existing:
        return existing
    now_pe = datetime.now(ZoneInfo("America/Lima")); generation_date = now_pe.date()
    issued_pe = issued_at.astimezone(ZoneInfo("America/Lima"))
    if (generation_date - issued_pe.date()).days > 7:
        raise AnnulmentConflict("Comprobante fuera del plazo normativo configurado")
    communication_type = "RC" if document_type == "03" else "RA"
    scope = f"{tenant_id}:{issuer_ruc}:{environment}:{communication_type}:{generation_date}"
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:scope))"), {"scope": scope})
    sequence = (db.scalar(select(func.coalesce(func.max(FiscalAnnulment.sequence), 0)).where(
        FiscalAnnulment.tenant_id == tenant_id, FiscalAnnulment.issuer_ruc == issuer_ruc,
        FiscalAnnulment.environment == environment, FiscalAnnulment.communication_type == communication_type,
        FiscalAnnulment.generation_date == generation_date)) or 0) + 1
    source = {"id": external_document_id, "type": document_type, "series": series, "number": number,
              "issued_at": issued_at.isoformat(), "environment": environment,
              "issuer": {"ruc": issuer_ruc, "legal_name": (snapshot.get("issuer") or {}).get("legal_name")},
              "customer": snapshot.get("customer") or {}, "totals": snapshot.get("totals") or {}}
    request = {"external_document_id": external_document_id, "reason": reason, "reason_code": reason_code}
    item = FiscalAnnulment(tenant_id=tenant_id, external_document_id=external_document_id,
        issuer_ruc=issuer_ruc, environment=environment, communication_type=communication_type,
        generation_date=generation_date, sequence=sequence,
        identifier=f"{communication_type}-{generation_date:%Y%m%d}-{sequence:03d}",
        original_document_type=document_type, original_series=series, original_number=number,
        original_issued_at=issued_at, original_snapshot_hash=hashlib.sha256(_canonical(source).encode()).hexdigest(),
        original_snapshot_json=_canonical(source), reason_code=reason_code, reason=reason,
        idempotency_key=f"nubefact:{external_document_id}", request_hash=hashlib.sha256(_canonical(request).encode()).hexdigest())
    db.add(item); db.flush()
    return item


def transmit(db: Session, item: FiscalAnnulment) -> FiscalAnnulment:
    """Use the exact RA/RC prepare/send flow for an already reserved aggregate."""
    from plugins.fiscal_annulments.backend.services import adapter_client, events
    if item.transport_status != "PENDING":
        return item
    payload = adapter_payload(item)
    prepared = adapter_client.prepare(payload, tenant_id=item.tenant_id)
    apply_prepared(item, str(prepared["signed_xml_base64"]), str(prepared["xml_sha256"]))
    db.flush(); db.commit()
    item = get(db, tenant_id=item.tenant_id, annulment_id=item.id, lock=True)
    if item is None: raise AnnulmentNotFound("Anulación fiscal no encontrada")
    item.transport_status = "SENDING"; db.commit()
    try:
        response = adapter_client.send(payload, item.signed_xml_base64 or "", item.xml_hash or "", tenant_id=item.tenant_id)
    except adapter_client.AmbiguousTransportError as exc:
        item.transport_status = "TIMEOUT"; item.tax_status = "UNKNOWN"; item.response_json = _canonical({"transport_error": str(exc)})
        events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status); db.commit(); return item
    except adapter_client.PreTransportError:
        item.transport_status = "ERROR"; events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status); db.commit(); raise
    apply_submission(db, item, response)
    events.notify_change(db, tenant_id=item.tenant_id, annulment_id=item.id, tax_status=item.tax_status, transport_status=item.transport_status); db.commit(); return item


def consult_ticket(item: FiscalAnnulment) -> dict:
    from plugins.fiscal_annulments.backend.services import adapter_client
    if not item.ticket:
        raise AnnulmentConflict("Ticket no disponible")
    return adapter_client.status(adapter_payload(item), item.ticket, tenant_id=item.tenant_id)


def reconcile(db: Session, *, tenant_id: str, annulment_id: str) -> FiscalAnnulment:
    item = get(db, tenant_id=tenant_id, annulment_id=annulment_id, lock=True)
    if item is None:
        raise AnnulmentNotFound("Anulación fiscal no encontrada")
    if item.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
        return item
    if not item.ticket:
        raise AnnulmentConflict("La anulación todavía no tiene ticket SUNAT")
    result = consult_ticket(item)
    apply_cdr(item, result)
    from plugins.fiscal_annulments.backend.services import events

    events.notify_change(
        db,
        tenant_id=item.tenant_id,
        annulment_id=item.id,
        tax_status=item.tax_status,
        transport_status=item.transport_status,
    )
    db.commit()
    return item


def get_by_original(
    db: Session, *, tenant_id: str, original_document_id: str
) -> FiscalAnnulment | None:
    items = list(
        db.scalars(
            select(FiscalAnnulment)
            .where(
                FiscalAnnulment.tenant_id == tenant_id,
                FiscalAnnulment.original_document_id == original_document_id,
            )
            .order_by(FiscalAnnulment.created_at.desc())
        ).all()
    )
    accepted = {"ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"}
    return next((item for item in items if item.tax_status in accepted), items[0] if items else None)


def list_for_tenant(db: Session, *, tenant_id: str) -> list[FiscalAnnulment]:
    return list(
        db.scalars(
            select(FiscalAnnulment)
            .where(FiscalAnnulment.tenant_id == tenant_id)
            .order_by(FiscalAnnulment.created_at.asc())
        ).all()
    )


def get(db: Session, *, tenant_id: str, annulment_id: str, lock: bool = False) -> FiscalAnnulment | None:
    query = select(FiscalAnnulment).where(FiscalAnnulment.id == annulment_id, FiscalAnnulment.tenant_id == tenant_id)
    return db.scalar(query.with_for_update() if lock else query)


def apply_prepared(item: FiscalAnnulment, signed_xml_base64: str, xml_hash: str) -> None:
    raw = __import__("base64").b64decode(signed_xml_base64, validate=True)
    if hashlib.sha256(raw).hexdigest() != xml_hash:
        raise AnnulmentConflict("Hash de XML firmado inválido")
    if item.transport_status != "PENDING":
        raise AnnulmentConflict("La anulación ya fue preparada")
    item.signed_xml_base64 = signed_xml_base64; item.xml_hash = xml_hash; item.transport_status = "PREPARED"


def apply_submission(db: Session, item: FiscalAnnulment, response: dict) -> None:
    from plugins.fiscal_queue.backend.services.queue import enqueue_annulment_ticket
    item.response_json = _canonical({k: v for k, v in response.items() if k not in ("credentials", "password")})
    item.sent_at = datetime.now(UTC)
    if response.get("timeout") or response.get("transport_error"):
        item.transport_status = "TIMEOUT"; item.tax_status = "UNKNOWN"; return
    item.transport_status = "SENT"
    ticket = str(response.get("ticket") or "")
    if ticket:
        item.ticket = ticket; item.tax_status = "PENDING"; enqueue_annulment_ticket(db, item); return
    apply_cdr(item, response)


def apply_cdr(item: FiscalAnnulment, response: dict) -> None:
    cdr = str(response.get("cdr_zip_base64") or "")
    if cdr:
        raw = __import__("base64").b64decode(cdr, validate=True); item.cdr_zip_base64 = cdr; item.cdr_hash = hashlib.sha256(raw).hexdigest()
    item.cdr_code = str(response.get("code") or response.get("cdr_code") or "")
    item.cdr_description = str(response.get("description") or "")
    item.cdr_observations_json = _canonical(response.get("observations") or [])
    if item.cdr_code == "0":
        item.tax_status = "ACCEPTED_WITH_OBSERVATIONS" if response.get("observations") else "ACCEPTED"
    elif item.cdr_code and item.cdr_code != "98": item.tax_status = "REJECTED"
    else: item.tax_status = "PENDING"
