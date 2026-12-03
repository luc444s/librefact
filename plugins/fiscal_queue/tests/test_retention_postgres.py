from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from plugins.fiscal_queue.backend.models import FiscalJob, FiscalJobArchive
from plugins.fiscal_queue.backend.services import queue, retention


def _job(db, tenant_id: str, entity: str, status: str) -> FiscalJob:
    job = queue.enqueue(db, tenant_id=tenant_id, environment="BETA", issuer_ruc="20123456789", job_type=queue.GRE_TICKET_JOB, entity_type=queue.GRE_ENTITY, entity_id=entity, payload={"document_id": entity})
    job.status = status
    job.updated_at = datetime.now(UTC) - timedelta(days=400)
    if status in ("COMPLETED", "CANCELLED"):
        job.completed_at = job.updated_at
    db.flush()
    return job


def test_retention_dry_run_does_not_mutate_and_real_run_archives_first(db, tenant_id):
    eligible = _job(db, tenant_id, "eligible", "COMPLETED")
    db.commit()
    eligible_id = eligible.id

    assert retention.retain(db, tenant_id=tenant_id, retention_days=365, dry_run=True) == 1
    db.commit()
    assert db.get(FiscalJob, eligible_id) is not None
    assert db.scalar(select(FiscalJobArchive).where(FiscalJobArchive.source_job_id == eligible_id)) is None

    assert retention.retain(db, tenant_id=tenant_id, retention_days=365, dry_run=False) == 1
    db.commit()
    assert db.get(FiscalJob, eligible_id) is None
    archive = db.scalar(select(FiscalJobArchive).where(FiscalJobArchive.source_job_id == eligible_id))
    assert archive is not None and len(archive.payload_hash) == 64


def test_retention_protects_active_manual_dead_recent_and_other_tenant(db, tenant_id, second_tenant_id):
    protected = [
        _job(db, tenant_id, "active", "PENDING"),
        _job(db, tenant_id, "manual", "MANUAL_REVIEW"),
        _job(db, tenant_id, "dead", "DEAD"),
    ]
    recent = _job(db, tenant_id, "recent", "COMPLETED")
    recent.updated_at = datetime.now(UTC)
    other = _job(db, second_tenant_id, "other", "COMPLETED")
    db.commit()

    assert retention.retain(db, tenant_id=tenant_id, retention_days=365, dry_run=False) == 0
    db.commit()
    ids = {row.id for row in protected} | {recent.id, other.id}
    persisted = set(db.execute(text("SELECT id FROM fiscal_jobs WHERE id = ANY(:ids)"), {"ids": list(ids)}).scalars())
    assert persisted == ids
