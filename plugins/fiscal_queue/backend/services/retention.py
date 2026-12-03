from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import FiscalJob, FiscalJobArchive, FiscalJobAttempt, new_uuid


def retain(db: Session, *, tenant_id: str, retention_days: int = 365, batch_size: int = 100, dry_run: bool = True) -> int:
    """Archive then purge attended final detail in a bounded tenant batch."""
    cutoff = datetime.now(UTC) - timedelta(days=max(retention_days, 1))
    jobs = list(db.scalars(select(FiscalJob).where(
        FiscalJob.tenant_id == tenant_id,
        FiscalJob.status.in_(("COMPLETED", "CANCELLED")),
        FiscalJob.updated_at < cutoff,
    ).order_by(FiscalJob.updated_at).limit(min(max(batch_size, 1), 1000)).with_for_update(skip_locked=True)))
    if dry_run:
        return len(jobs)
    for job in jobs:
        digest = hashlib.sha256(json.dumps(job.payload_json, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        db.execute(insert(FiscalJobArchive).values(id=new_uuid(), source_job_id=job.id, tenant_id=job.tenant_id, job_type=job.job_type, entity_type=job.entity_type, entity_id=job.entity_id, final_status=job.status, attempt_count=job.attempt_count, payload_hash=digest, correlation_id=job.correlation_id, created_at=job.created_at, completed_at=job.completed_at).on_conflict_do_nothing(index_elements=["source_job_id"]))
        db.flush()
        if db.scalar(select(FiscalJobArchive.id).where(FiscalJobArchive.source_job_id == job.id)) is None:
            raise RuntimeError("No se confirmó el archivo; retención abortada")
        db.execute(delete(FiscalJobAttempt).where(FiscalJobAttempt.job_id == job.id))
        db.delete(job)
    db.flush()
    return len(jobs)
