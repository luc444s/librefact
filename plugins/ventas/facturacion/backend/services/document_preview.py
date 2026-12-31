from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.ventas.facturacion.backend.models import (
    FiscalCreditNote,
    FiscalDebitNote,
    FiscalEmission,
)
from plugins.ventas.facturacion.backend.schemas.preview import (
    FiscalDocumentPreviewRead,
    FiscalPreviewCertificate,
    FiscalPreviewCustomer,
    FiscalPreviewDocument,
    FiscalPreviewIssuer,
    FiscalPreviewItem,
    FiscalPreviewQr,
    FiscalPreviewReference,
    FiscalPreviewStatus,
    FiscalPreviewTotals,
)
from plugins.ventas.facturacion.backend.services.fiscal_qr import (
    build_fiscal_qr,
    build_qr_payload,
    digest_value_from_xml_path,
    extract_digest_value,
)


class PreviewError(Exception):
    """Base error for read-only fiscal previews."""

    code = "PREVIEW_ERROR"


class PreviewNotFound(PreviewError):
    code = "PREVIEW_NOT_FOUND"


class PreviewSnapshotMissing(PreviewError):
    code = "PREVIEW_SNAPSHOT_MISSING"


class PreviewSnapshotInvalid(PreviewError):
    code = "PREVIEW_SNAPSHOT_INVALID"


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list:
    return value if isinstance(value, list) else []


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value if value is not None else default)
    except (TypeError, ValueError):
        return default


def _integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_snapshot(raw: str | None) -> dict:
    """Load an immutable fiscal snapshot, preserving its original shape."""
    if not raw:
        raise PreviewSnapshotMissing("Snapshot fiscal no encontrado")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise PreviewSnapshotInvalid("Snapshot fiscal inválido") from exc
    if not isinstance(value, dict) or not value:
        raise PreviewSnapshotInvalid("Snapshot fiscal inválido")
    return value


def _parse_optional_json(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def extract_certificate_legal_name(subject: str | None) -> str | None:
    """Derive the issuer legal name from slash- or comma-delimited subjects."""
    if not subject:
        return None
    found: dict[str, str] = {}
    for part in re.split(r"[,/]", subject):
        key, separator, value = part.partition("=")
        if not separator:
            continue
        normalized = key.strip().upper()
        cleaned = value.strip().strip('"')
        if normalized in {"O", "CN"} and cleaned and normalized not in found:
            found[normalized] = cleaned
    return found.get("O") or found.get("CN")


def _address_text(value: Any) -> str | None:
    if isinstance(value, str):
        return _text(value)
    if not isinstance(value, dict):
        return None
    direct = _text(value.get("direccion") or value.get("address"))
    parts = [direct]
    for key in ("distrito", "provincia", "departamento"):
        parts.append(_text(value.get(key)))
    unique: list[str] = []
    for part in parts:
        if part and part not in unique:
            unique.append(part)
    return ", ".join(unique) or None


def certificate_metadata(certificate: ConfigSunatCertificate | None) -> FiscalPreviewCertificate | None:
    """Return only non-secret certificate metadata for display."""
    if certificate is None:
        return None
    return FiscalPreviewCertificate(
        ruc=_text(getattr(certificate, "ruc", None)),
        legal_name=extract_certificate_legal_name(getattr(certificate, "subject", None)),
        subject=_text(getattr(certificate, "subject", None)),
        issuer=_text(getattr(certificate, "issuer", None)),
        serial=_text(getattr(certificate, "serial", None)),
        not_before=getattr(certificate, "not_before", None),
        not_after=getattr(certificate, "not_after", None),
        fingerprint_sha256=_text(getattr(certificate, "fingerprint_sha256", None)),
    )


def _certificate_for(
    db: Session, *, tenant_id: str, ruc: str | None
) -> FiscalPreviewCertificate | None:
    if not ruc:
        return None
    certificate = db.scalar(
        select(ConfigSunatCertificate).where(
            ConfigSunatCertificate.tenant_id == tenant_id,
            ConfigSunatCertificate.ruc == ruc,
        )
    )
    return certificate_metadata(certificate)


def _formatted_number(series: str, number: int) -> str:
    return f"{series}-{number:08d}" if series else str(number)


def _document_block(
    *,
    series: Any,
    number: Any,
    document_type: Any,
    issue_date: Any,
    currency: Any,
    environment: Any,
) -> FiscalPreviewDocument:
    normalized_series = _text(series) or ""
    normalized_number = _integer(number)
    return FiscalPreviewDocument(
        series=normalized_series,
        number=normalized_number,
        formatted_number=_formatted_number(normalized_series, normalized_number),
        document_type=_text(document_type) or "",
        issue_date=_parse_date(issue_date),
        currency=_text(currency) or "PEN",
        environment=_text(environment),
    )


def _issuer_block(payload: dict, certificate: FiscalPreviewCertificate | None) -> FiscalPreviewIssuer:
    issuer = _mapping(payload.get("issuer"))
    return FiscalPreviewIssuer(
        ruc=(certificate.ruc if certificate else None) or _text(issuer.get("ruc")),
        legal_name=(certificate.legal_name if certificate else None)
        or _text(issuer.get("legal_name")),
        address=_address_text(issuer.get("address")),
    )


def _customer_block(payload: dict) -> FiscalPreviewCustomer:
    customer = _mapping(payload.get("customer"))
    return FiscalPreviewCustomer(
        document_type=_text(customer.get("document_type")),
        document_number=_text(customer.get("document_number")),
        legal_name=_text(customer.get("legal_name")),
        address=_address_text(customer.get("address")),
    )


def _items_block(payload: dict) -> list[FiscalPreviewItem]:
    items: list[FiscalPreviewItem] = []
    for index, raw_item in enumerate(_sequence(payload.get("items")), start=1):
        item = _mapping(raw_item)
        items.append(
            FiscalPreviewItem(
                line=_integer(item.get("line_number"), index),
                description=_text(item.get("description")) or "",
                quantity=_number(item.get("quantity")),
                unit_value=_number(item.get("unit_value")),
                subtotal=_number(item.get("subtotal") or item.get("taxable")),
                igv=_number(item.get("igv")),
                total=_number(item.get("total")),
                tax_rate=_number(item.get("tax_rate")),
                tax_affectation_code=_text(item.get("tax_affectation_code")) or "10",
            )
        )
    return items


def _totals_block(payload: dict, document: FiscalPreviewDocument) -> FiscalPreviewTotals:
    totals = _mapping(payload.get("totals"))
    items = _sequence(payload.get("items"))
    discount = totals.get("discount")
    if discount is None:
        discount = sum(_number(_mapping(item).get("discount")) for item in items)
    return FiscalPreviewTotals(
        taxable=_number(totals.get("taxable") or totals.get("base")),
        igv=_number(totals.get("igv")),
        total=_number(totals.get("total")),
        discount=_number(discount),
        currency=_text(totals.get("currency")) or document.currency,
    )


def _reference_block(payload: dict) -> FiscalPreviewReference | None:
    reference = _mapping(payload.get("reference"))
    if not reference:
        return None
    series = _text(reference.get("serie") or reference.get("series"))
    number_value = reference.get("number")
    number = _integer(number_value) if number_value is not None else None
    return FiscalPreviewReference(
        document_type=_text(reference.get("document_type")),
        series=series,
        number=number,
        formatted_number=(
            _formatted_number(series, number) if series and number is not None else None
        ),
        reason_code=_text(reference.get("reason_code")),
        reason=_text(reference.get("reason")),
    )


def _status_block(
    *,
    transport_status: Any,
    tax_status: Any,
    sunat_code: Any = None,
    sunat_description: Any = None,
    cdr_code: Any = None,
    cdr_description: Any = None,
    ticket: Any = None,
) -> FiscalPreviewStatus:
    return FiscalPreviewStatus(
        transport_status=_text(transport_status),
        tax_status=_text(tax_status),
        sunat_code=_text(sunat_code),
        sunat_description=_text(sunat_description),
        cdr_code=_text(cdr_code),
        cdr_description=_text(cdr_description),
        ticket=_text(ticket),
    )


def _qr_block(
    *,
    document: FiscalPreviewDocument,
    issuer: FiscalPreviewIssuer,
    customer: FiscalPreviewCustomer,
    totals: FiscalPreviewTotals,
    digest_value: str | None = None,
    signed_xml: str | bytes | None = None,
    xml_signed: str | bytes | None = None,
    document_type_fallback: Any = None,
) -> FiscalPreviewQr | None:
    digest = digest_value or extract_digest_value(signed_xml or xml_signed)
    if not digest:
        return None
    payload = build_qr_payload(
        issuer_ruc=issuer.ruc,
        document_type=document.document_type or document_type_fallback,
        series=document.series,
        number=document.number,
        total=totals.total,
        igv=totals.igv,
        issue_date=document.issue_date,
        customer_document_type=customer.document_type,
        customer_document_number=customer.document_number,
        digest_value=digest,
    )
    return build_fiscal_qr(payload)


def build_emission_preview(
    emission: FiscalEmission,
    payload: dict,
    certificate: FiscalPreviewCertificate | None = None,
    digest_value: str | None = None,
    *,
    signed_xml: str | bytes | None = None,
    xml_signed: str | bytes | None = None,
) -> FiscalDocumentPreviewRead:
    """Build the invoice/boleta preview strictly from the immutable payload."""
    document_data = _mapping(payload.get("document"))
    if not document_data or not payload.get("totals"):
        raise PreviewSnapshotInvalid("Snapshot fiscal inválido")
    created_at = getattr(emission, "created_at", None)
    document = _document_block(
        series=document_data.get("serie") or getattr(emission, "document_series", None),
        number=document_data.get("number") or getattr(emission, "document_number", None),
        document_type=getattr(emission, "document_type", None),
        issue_date=document_data.get("issue_date") or created_at,
        currency=document_data.get("currency"),
        environment=getattr(emission, "environment", None),
    )
    issuer = _issuer_block(payload, certificate)
    customer = _customer_block(payload)
    totals = _totals_block(payload, document)
    qr = _qr_block(
        document=document,
        issuer=FiscalPreviewIssuer(
            ruc=_text(_mapping(payload.get("issuer")).get("ruc")) or issuer.ruc,
            legal_name=issuer.legal_name,
            address=issuer.address,
        ),
        customer=customer,
        totals=totals,
        digest_value=digest_value,
        signed_xml=signed_xml,
        xml_signed=xml_signed,
        document_type_fallback=document_data.get("type"),
    )
    return FiscalDocumentPreviewRead(
        kind="invoice",
        document=document,
        issuer=issuer,
        customer=customer,
        items=_items_block(payload),
        totals=totals,
        reference=_reference_block(payload),
        status=_status_block(
            transport_status=getattr(emission, "status", None),
            tax_status=getattr(emission, "status", None),
            sunat_code=getattr(emission, "sunat_code", None),
            sunat_description=getattr(emission, "sunat_description", None),
            cdr_code=getattr(emission, "cdr_response_code", None)
            or getattr(emission, "sunat_code", None),
            cdr_description=getattr(emission, "cdr_description", None),
        ),
        certificate=certificate,
        qr=qr,
    )


def _note_status(note: FiscalCreditNote | FiscalDebitNote) -> FiscalPreviewStatus:
    response = _parse_optional_json(getattr(note, "response_json", None))
    cdr_code = getattr(note, "cdr_code", None)
    return _status_block(
        transport_status=getattr(note, "transport_status", None),
        tax_status=getattr(note, "tax_status", None),
        sunat_code=response.get("sunat_code") or cdr_code,
        sunat_description=response.get("sunat_description")
        or response.get("description")
        or response.get("cdr_description"),
        cdr_code=cdr_code or response.get("cdr_code"),
        cdr_description=response.get("cdr_description") or response.get("description"),
        ticket=response.get("ticket"),
    )


def _build_note_preview(
    note: FiscalCreditNote | FiscalDebitNote,
    snapshot: dict,
    *,
    kind: str,
    document_type: str,
    certificate: FiscalPreviewCertificate | None,
    digest_value: str | None = None,
    signed_xml: str | bytes | None = None,
    xml_signed: str | bytes | None = None,
) -> FiscalDocumentPreviewRead:
    document_data = _mapping(snapshot.get("document"))
    if not document_data or not snapshot.get("totals"):
        raise PreviewSnapshotInvalid("Snapshot fiscal inválido")
    document = _document_block(
        series=document_data.get("serie")
        or document_data.get("series")
        or getattr(note, "series", None),
        number=document_data.get("number") or getattr(note, "number", None),
        document_type=document_type,
        issue_date=document_data.get("issue_date"),
        currency=document_data.get("currency") or getattr(note, "currency", None),
        environment=getattr(note, "environment", None),
    )
    issuer = _issuer_block(snapshot, certificate)
    customer = _customer_block(snapshot)
    totals = _totals_block(snapshot, document)
    qr = _qr_block(
        document=document,
        issuer=FiscalPreviewIssuer(
            ruc=_text(_mapping(snapshot.get("issuer")).get("ruc")) or issuer.ruc,
            legal_name=issuer.legal_name,
            address=issuer.address,
        ),
        customer=customer,
        totals=totals,
        digest_value=digest_value,
        signed_xml=signed_xml,
        xml_signed=xml_signed,
        document_type_fallback=document_data.get("type"),
    )
    return FiscalDocumentPreviewRead(
        kind=kind,  # type: ignore[arg-type]
        document=document,
        issuer=issuer,
        customer=customer,
        items=_items_block(snapshot),
        totals=totals,
        reference=_reference_block(snapshot),
        status=_note_status(note),
        certificate=certificate,
        qr=qr,
    )


def build_credit_note_preview(
    note: FiscalCreditNote,
    snapshot: dict,
    certificate: FiscalPreviewCertificate | None = None,
    digest_value: str | None = None,
    *,
    signed_xml: str | bytes | None = None,
    xml_signed: str | bytes | None = None,
) -> FiscalDocumentPreviewRead:
    return _build_note_preview(
        note,
        snapshot,
        kind="credit_note",
        document_type="NOTA_CREDITO",
        certificate=certificate,
        digest_value=digest_value,
        signed_xml=signed_xml,
        xml_signed=xml_signed,
    )


def build_debit_note_preview(
    note: FiscalDebitNote,
    snapshot: dict,
    certificate: FiscalPreviewCertificate | None = None,
    digest_value: str | None = None,
    *,
    signed_xml: str | bytes | None = None,
    xml_signed: str | bytes | None = None,
) -> FiscalDocumentPreviewRead:
    return _build_note_preview(
        note,
        snapshot,
        kind="debit_note",
        document_type="NOTA_DEBITO",
        certificate=certificate,
        digest_value=digest_value,
        signed_xml=signed_xml,
        xml_signed=xml_signed,
    )


def emission_preview(
    db: Session, *, tenant_id: str, emission_id: str
) -> FiscalDocumentPreviewRead:
    emission = db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.id == emission_id,
            FiscalEmission.tenant_id == tenant_id,
        )
    )
    if emission is None:
        raise PreviewNotFound("Emisión no encontrada")
    payload = parse_snapshot(emission.request_payload)
    issuer = _mapping(payload.get("issuer"))
    certificate = _certificate_for(
        db, tenant_id=tenant_id, ruc=_text(issuer.get("ruc"))
    )
    digest_value = digest_value_from_xml_path(getattr(emission, "xml_path", None))
    return build_emission_preview(
        emission, payload, certificate, digest_value=digest_value
    )


def credit_note_preview(
    db: Session, *, tenant_id: str, note_id: str
) -> FiscalDocumentPreviewRead:
    note = db.scalar(
        select(FiscalCreditNote).where(
            FiscalCreditNote.id == note_id,
            FiscalCreditNote.tenant_id == tenant_id,
        )
    )
    if note is None:
        raise PreviewNotFound("Nota de crédito no encontrada")
    snapshot = parse_snapshot(note.snapshot_json)
    issuer = _mapping(snapshot.get("issuer"))
    certificate = _certificate_for(
        db, tenant_id=tenant_id, ruc=_text(issuer.get("ruc"))
    )
    digest_value = digest_value_from_xml_path(getattr(note, "xml_path", None))
    return build_credit_note_preview(
        note, snapshot, certificate, digest_value=digest_value
    )


def debit_note_preview(
    db: Session, *, tenant_id: str, note_id: str
) -> FiscalDocumentPreviewRead:
    note = db.scalar(
        select(FiscalDebitNote).where(
            FiscalDebitNote.id == note_id,
            FiscalDebitNote.tenant_id == tenant_id,
        )
    )
    if note is None:
        raise PreviewNotFound("Nota de débito no encontrada")
    snapshot = parse_snapshot(note.snapshot_json)
    issuer = _mapping(snapshot.get("issuer"))
    certificate = _certificate_for(
        db, tenant_id=tenant_id, ruc=_text(issuer.get("ruc"))
    )
    digest_value = digest_value_from_xml_path(getattr(note, "xml_path", None))
    return build_debit_note_preview(
        note, snapshot, certificate, digest_value=digest_value
    )


def annulment_status_block(
    *,
    transport_status: Any,
    tax_status: Any,
    cdr_code: Any = None,
    cdr_description: Any = None,
    ticket: Any = None,
) -> FiscalPreviewStatus:
    return _status_block(
        transport_status=transport_status,
        tax_status=tax_status,
        cdr_code=cdr_code,
        cdr_description=cdr_description,
        ticket=ticket,
    )


def annulment_reference(
    *,
    document_type: Any,
    series: Any,
    number: Any,
    reason_code: Any,
    reason: Any,
) -> FiscalPreviewReference:
    normalized_series = _text(series)
    normalized_number = _integer(number) if number is not None else None
    return FiscalPreviewReference(
        document_type=_text(document_type),
        series=normalized_series,
        number=normalized_number,
        formatted_number=(
            _formatted_number(normalized_series, normalized_number)
            if normalized_series and normalized_number is not None
            else None
        ),
        reason_code=_text(reason_code),
        reason=_text(reason),
    )


def annulment_document_block(
    *,
    series: Any,
    number: Any,
    document_type: Any,
    issue_date: Any,
    currency: Any,
    environment: Any,
) -> FiscalPreviewDocument:
    return _document_block(
        series=series,
        number=number,
        document_type=document_type,
        issue_date=issue_date,
        currency=currency,
        environment=environment,
    )


def annulment_issuer_block(
    payload: dict, certificate: FiscalPreviewCertificate | None
) -> FiscalPreviewIssuer:
    return _issuer_block(payload, certificate)


def annulment_customer_block(payload: dict) -> FiscalPreviewCustomer:
    return _customer_block(payload)


def annulment_totals_block(
    payload: dict, document: FiscalPreviewDocument
) -> FiscalPreviewTotals:
    return _totals_block(payload, document)


__all__ = [
    "PreviewError",
    "PreviewNotFound",
    "PreviewSnapshotInvalid",
    "PreviewSnapshotMissing",
    "annulment_customer_block",
    "annulment_document_block",
    "annulment_issuer_block",
    "annulment_reference",
    "annulment_status_block",
    "annulment_totals_block",
    "build_credit_note_preview",
    "build_debit_note_preview",
    "build_emission_preview",
    "certificate_metadata",
    "credit_note_preview",
    "debit_note_preview",
    "emission_preview",
    "extract_certificate_legal_name",
    "parse_snapshot",
]
