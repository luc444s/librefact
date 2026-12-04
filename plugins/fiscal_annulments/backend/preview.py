from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.fiscal_annulments.backend.models import FiscalAnnulment
from plugins.ventas.facturacion.backend.schemas.preview import (
    FiscalDocumentPreviewRead,
    FiscalPreviewAnnulment,
)
from plugins.ventas.facturacion.backend.services.document_preview import (
    PreviewNotFound,
    PreviewSnapshotInvalid,
    _mapping,
    _text,
    annulment_customer_block,
    annulment_document_block,
    annulment_issuer_block,
    annulment_reference,
    annulment_status_block,
    annulment_totals_block,
    certificate_metadata,
    parse_snapshot,
)


def build_annulment_preview(
    annulment: FiscalAnnulment,
    snapshot: dict,
    certificate=None,
) -> FiscalDocumentPreviewRead:
    """Build a constancia de anulación, never a simulated invoice."""
    totals = _mapping(snapshot.get("totals"))
    if not snapshot.get("issuer") or not totals:
        raise PreviewSnapshotInvalid("Snapshot de anulación inválido")

    document = annulment_document_block(
        series=snapshot.get("series") or getattr(annulment, "original_series", None),
        number=snapshot.get("number") or getattr(annulment, "original_number", None),
        document_type=snapshot.get("type")
        or getattr(annulment, "original_document_type", None),
        issue_date=snapshot.get("issued_at")
        or getattr(annulment, "original_issued_at", None),
        currency=totals.get("currency") or "PEN",
        environment=snapshot.get("environment")
        or getattr(annulment, "environment", None),
    )

    annulment_block = FiscalPreviewAnnulment(
        id=str(getattr(annulment, "id", "")),
        identifier=_text(getattr(annulment, "identifier", None)) or "",
        communication_type=_text(getattr(annulment, "communication_type", None)) or "",
        generation_date=getattr(annulment, "generation_date", None),
        sequence=int(getattr(annulment, "sequence", 0) or 0),
        reason_code=_text(getattr(annulment, "reason_code", None)),
        reason=_text(getattr(annulment, "reason", None)),
        tax_status=_text(getattr(annulment, "tax_status", None)),
        transport_status=_text(getattr(annulment, "transport_status", None)),
    )

    return FiscalDocumentPreviewRead(
        kind="annulment",
        document=document,
        issuer=annulment_issuer_block(snapshot, certificate),
        customer=annulment_customer_block(snapshot),
        items=[],
        totals=annulment_totals_block(snapshot, document),
        reference=annulment_reference(
            document_type=snapshot.get("type")
            or getattr(annulment, "original_document_type", None),
            series=snapshot.get("series")
            or getattr(annulment, "original_series", None),
            number=snapshot.get("number")
            or getattr(annulment, "original_number", None),
            reason_code=getattr(annulment, "reason_code", None),
            reason=getattr(annulment, "reason", None),
        ),
        status=annulment_status_block(
            transport_status=getattr(annulment, "transport_status", None),
            tax_status=getattr(annulment, "tax_status", None),
            cdr_code=getattr(annulment, "cdr_code", None),
            cdr_description=getattr(annulment, "cdr_description", None),
            ticket=getattr(annulment, "ticket", None),
        ),
        certificate=certificate,
        annulment=annulment_block,
    )


def annulment_preview(
    db: Session, *, tenant_id: str, annulment_id: str
) -> FiscalDocumentPreviewRead:
    annulment = db.scalar(
        select(FiscalAnnulment).where(
            FiscalAnnulment.id == annulment_id,
            FiscalAnnulment.tenant_id == tenant_id,
        )
    )
    if annulment is None:
        raise PreviewNotFound("Anulación fiscal no encontrada")

    snapshot = parse_snapshot(annulment.original_snapshot_json)
    issuer = _mapping(snapshot.get("issuer"))
    ruc = _text(issuer.get("ruc")) or _text(getattr(annulment, "issuer_ruc", None))
    certificate = None
    if ruc:
        model = db.scalar(
            select(ConfigSunatCertificate).where(
                ConfigSunatCertificate.tenant_id == tenant_id,
                ConfigSunatCertificate.ruc == ruc,
            )
        )
        certificate = certificate_metadata(model)
    return build_annulment_preview(annulment, snapshot, certificate)


__all__ = ["annulment_preview", "build_annulment_preview"]
