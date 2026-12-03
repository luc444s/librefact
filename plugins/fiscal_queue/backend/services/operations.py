from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import FiscalJob, FiscalJobAction, new_uuid, utc_now

OPERABLE_STATUSES = ("MANUAL_REVIEW", "DEAD")


def list_jobs(db: Session, *, tenant_id: str, limit: int = 100, offset: int = 0) -> list[FiscalJob]:
    return list(db.scalars(select(FiscalJob).where(FiscalJob.tenant_id == tenant_id, FiscalJob.status.in_(OPERABLE_STATUSES)).order_by(FiscalJob.updated_at).limit(min(max(limit, 1), 200)).offset(max(offset, 0))))


def get_job(db: Session, *, tenant_id: str, job_id: str, lock: bool = False) -> FiscalJob | None:
    statement = select(FiscalJob).where(FiscalJob.id == job_id, FiscalJob.tenant_id == tenant_id)
    return db.scalar(statement.with_for_update() if lock else statement)


def act(db: Session, *, tenant_id: str, job_id: str, actor_id: str, action: str, reason: str, correlation_id: str | None = None) -> FiscalJob | None:
    if action not in ("requeue", "cancel", "acknowledge") or not actor_id.strip() or not reason.strip():
        raise ValueError("Acción, actor y motivo son obligatorios")
    job = get_job(db, tenant_id=tenant_id, job_id=job_id, lock=True)
    if job is None:
        return None
    if job.status not in OPERABLE_STATUSES:
        raise ValueError("El trabajo no requiere atención humana")
    previous = job.status
    if action == "requeue":
        job.status = "PENDING"
        job.available_at = utc_now()
        job.attempt_count = 0
        job.completed_at = None
    else:
        job.status = "CANCELLED"
        job.completed_at = utc_now()
    job.locked_by = job.locked_at = job.locked_until = None
    job.updated_at = utc_now()
    db.add(FiscalJobAction(job_id=job.id, tenant_id=tenant_id, actor_id=actor_id, action=action, reason=reason, previous_status=previous, new_status=job.status, correlation_id=correlation_id or new_uuid()))
    db.flush()
    return job
