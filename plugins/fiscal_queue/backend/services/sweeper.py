from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import ACTIVE_JOB_STATUSES, FiscalJob
from plugins.fiscal_queue.backend.services import queue
from plugins.gre.backend.models import GreDocument
from plugins.ventas.facturacion.backend.models import FiscalEmission

GRE_PENDING_TAX_STATUSES = ("PENDING", "UNKNOWN")


def enqueue_pending_gre_jobs(db: Session, *, limit: int = 100) -> int:
    """Reconstruct missing GRE ticket jobs without duplicating active ones."""
    if limit < 1:
        return 0

    active_job = (
        select(FiscalJob.id)
        .where(
            FiscalJob.tenant_id == GreDocument.tenant_id,
            FiscalJob.job_type == queue.GRE_TICKET_JOB,
            FiscalJob.entity_type == queue.GRE_ENTITY,
            FiscalJob.entity_id == GreDocument.id,
            FiscalJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .exists()
    )
    documents = list(
        db.scalars(
            select(GreDocument)
            .where(
                GreDocument.doc_status == "ISSUED",
                GreDocument.ticket.is_not(None),
                GreDocument.tax_status.in_(GRE_PENDING_TAX_STATUSES),
                ~active_job,
            )
            .order_by(GreDocument.updated_at, GreDocument.created_at)
            .limit(limit)
        )
    )
    for document in documents:
        queue.enqueue_gre_ticket(db, document)
    db.flush()
    return len(documents)


def enqueue_missing_jobs(db: Session, *, limit: int = 100) -> int:
    """Repair both GRE and uncertain invoice/receipt jobs."""
    count = enqueue_pending_gre_jobs(db, limit=limit)
    remaining = max(limit - count, 0)
    if not remaining:
        return count
    active = select(FiscalJob.id).where(
        FiscalJob.tenant_id == FiscalEmission.tenant_id,
        FiscalJob.entity_type == queue.EMISSION_ENTITY,
        FiscalJob.entity_id == FiscalEmission.id,
        FiscalJob.status.in_(ACTIVE_JOB_STATUSES),
    ).exists()
    emissions = list(db.scalars(select(FiscalEmission).where(
        FiscalEmission.status == "UNKNOWN",
        FiscalEmission.document_type.in_(("FACTURA", "BOLETA")),
        ~active,
    ).order_by(FiscalEmission.updated_at).limit(remaining)))
    for emission in emissions:
        queue.enqueue_emission_reconciliation(db, emission)
    db.flush()
    return count + len(emissions)
