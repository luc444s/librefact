from __future__ import annotations

import os
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import FiscalJob
from plugins.fiscal_queue.backend.services import queue
from plugins.gre.backend.models import GreDocument
from plugins.ventas.facturacion.backend.models import FiscalEmission

GRE_PENDING_TAX_STATUSES = ("PENDING", "UNKNOWN")
STALE_PREPARED_SECONDS_ENV = "LIBREFACT_STALE_PREPARED_SECONDS"
DEFAULT_STALE_PREPARED_SECONDS = 300


def _stale_prepared_seconds() -> int:
    try:
        value = int(os.getenv(STALE_PREPARED_SECONDS_ENV, str(DEFAULT_STALE_PREPARED_SECONDS)))
    except ValueError:
        return DEFAULT_STALE_PREPARED_SECONDS
    return max(value, 1)


def _valid_prepared_artifact(emission: FiscalEmission) -> bool:
    return bool(
        isinstance(emission.xml_path, str)
        and emission.xml_path.strip()
        and isinstance(emission.xml_signed_hash, str)
        and re.fullmatch(r"[0-9a-fA-F]{64}", emission.xml_signed_hash)
        and isinstance(emission.xml_saved_at, datetime)
    )


def recover_stale_prepared_emissions(
    db: Session, *, limit: int = 100, now: datetime | None = None
) -> int:
    """Atomically mark abandoned prepared sends uncertain and enqueue consultation.

    Row locks serialize competing sweepers. The caller commits the status change
    and reconciliation job in one transaction. This path never invokes any
    emission or transport operation.
    """
    if limit < 1:
        return 0
    current = now or datetime.now(UTC)
    cutoff = current - timedelta(seconds=_stale_prepared_seconds())
    statement = (
        select(FiscalEmission)
        .where(
            FiscalEmission.status == "SENDING",
            FiscalEmission.document_type.in_(("FACTURA", "BOLETA")),
            FiscalEmission.xml_path.is_not(None),
            FiscalEmission.xml_signed_hash.is_not(None),
            FiscalEmission.xml_saved_at.is_not(None),
            FiscalEmission.xml_saved_at <= cutoff,
        )
        .order_by(FiscalEmission.xml_saved_at, FiscalEmission.updated_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    recovered = 0
    for emission in db.scalars(statement):
        if not _valid_prepared_artifact(emission) or emission.xml_saved_at > cutoff:
            continue
        emission.status = "UNKNOWN"
        queue.enqueue_emission_reconciliation(db, emission)
        recovered += 1
    db.flush()
    return recovered


def enqueue_pending_gre_jobs(db: Session, *, limit: int = 100) -> int:
    """Reconstruct missing GRE ticket jobs without reopening resolved ones.

    Any existing job counts as "already handled", not only active ones. A
    MANUAL_REVIEW (or any other final) job must not be recreated on every
    sweep, otherwise an unresolved document would generate an endless stream
    of duplicate manual-review jobs.
    """
    if limit < 1:
        return 0

    existing_job = (
        select(FiscalJob.id)
        .where(
            FiscalJob.tenant_id == GreDocument.tenant_id,
            FiscalJob.job_type == queue.GRE_TICKET_JOB,
            FiscalJob.entity_type == queue.GRE_ENTITY,
            FiscalJob.entity_id == GreDocument.id,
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
                ~existing_job,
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
    count = recover_stale_prepared_emissions(db, limit=limit)
    remaining = max(limit - count, 0)
    if not remaining:
        return count
    count += enqueue_pending_gre_jobs(db, limit=remaining)
    remaining = max(limit - count, 0)
    if not remaining:
        return count
    # A final MANUAL_REVIEW job already represents the resolution of an
    # uncertain emission. Recreating it on every sweep would loop forever in
    # environments without CDR consultation (for example SUNAT beta).
    existing_job = select(FiscalJob.id).where(
        FiscalJob.tenant_id == FiscalEmission.tenant_id,
        FiscalJob.entity_type == queue.EMISSION_ENTITY,
        FiscalJob.entity_id == FiscalEmission.id,
    ).exists()
    emissions = list(db.scalars(select(FiscalEmission).where(
        FiscalEmission.status == "UNKNOWN",
        FiscalEmission.document_type.in_(("FACTURA", "BOLETA")),
        ~existing_job,
    ).order_by(FiscalEmission.updated_at).limit(remaining)))
    for emission in emissions:
        queue.enqueue_emission_reconciliation(db, emission)
    db.flush()
    return count + len(emissions)
