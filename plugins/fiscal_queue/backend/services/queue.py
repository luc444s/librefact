from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import (
    ACTIVE_JOB_STATUSES,
    DEFAULT_MAX_ATTEMPTS,
    GRE_PRIORITY,
    JOB_TYPES,
    NOTE_PRIORITY,
    FiscalJob,
    FiscalJobAttempt,
    new_uuid,
)

GRE_TICKET_JOB = "GRE_TICKET_STATUS"
CREDIT_NOTE_JOB = "CREDIT_NOTE_RECONCILIATION"
DEBIT_NOTE_JOB = "DEBIT_NOTE_RECONCILIATION"
INVOICE_JOB = "INVOICE_RECONCILIATION"
RECEIPT_JOB = "RECEIPT_RECONCILIATION"
ANNULMENT_TICKET_JOB = "ANNULMENT_TICKET_STATUS"
EXTERNAL_DOCUMENT_JOB = "EXTERNAL_DOCUMENT_RECONCILIATION"
GRE_ENTITY = "GRE_DOCUMENT"
CREDIT_NOTE_ENTITY = "CREDIT_NOTE"
DEBIT_NOTE_ENTITY = "DEBIT_NOTE"
EMISSION_ENTITY = "FISCAL_EMISSION"
ANNULMENT_ENTITY = "FISCAL_ANNULMENT"
EXTERNAL_DOCUMENT_ENTITY = "NUBEFACT_REQUEST"


class QueueError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _default_priority(job_type: str) -> int:
    return GRE_PRIORITY if job_type == GRE_TICKET_JOB else NOTE_PRIORITY


def _deduplication_key(
    *,
    tenant_id: str,
    job_type: str,
    entity_type: str,
    entity_id: str,
    environment: str,
    issuer_ruc: str,
    payload_version: int,
) -> str:
    return ":".join(
        (
            tenant_id,
            job_type,
            entity_type,
            entity_id,
            environment,
            issuer_ruc,
            str(payload_version),
        )
    )


def enqueue(
    db: Session,
    *,
    tenant_id: str,
    environment: str,
    issuer_ruc: str,
    job_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
    payload_version: int = 1,
    priority: int | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    correlation_id: str | None = None,
    event_log_id: str | None = None,
    available_at: datetime | None = None,
) -> FiscalJob:
    """Insert a job unless an equivalent active job already exists.

    The database partial unique index is the concurrency authority. Repeated
    calls return the same active row instead of creating a second job.
    """
    if job_type not in JOB_TYPES:
        raise QueueError(f"Tipo de trabajo fiscal no soportado: {job_type}")

    now = _now()
    values = {
        "id": new_uuid(),
        "tenant_id": tenant_id,
        "environment": environment,
        "issuer_ruc": issuer_ruc,
        "job_type": job_type,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "deduplication_key": _deduplication_key(
            tenant_id=tenant_id,
            job_type=job_type,
            entity_type=entity_type,
            entity_id=entity_id,
            environment=environment,
            issuer_ruc=issuer_ruc,
            payload_version=payload_version,
        ),
        "payload_version": payload_version,
        "payload_json": payload,
        "status": "PENDING",
        "priority": priority if priority is not None else _default_priority(job_type),
        "attempt_count": 0,
        "max_attempts": max_attempts,
        "available_at": available_at or now,
        "correlation_id": correlation_id or new_uuid(),
        "event_log_id": event_log_id,
        "created_at": now,
        "updated_at": now,
    }
    db.execute(
        pg_insert(FiscalJob).values(**values).on_conflict_do_nothing()
    )
    db.flush()

    existing = db.scalar(
        select(FiscalJob)
        .where(
            FiscalJob.tenant_id == tenant_id,
            FiscalJob.job_type == job_type,
            FiscalJob.entity_type == entity_type,
            FiscalJob.entity_id == entity_id,
            FiscalJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .order_by(FiscalJob.created_at.desc())
        .limit(1)
    )
    if existing is None:  # pragma: no cover - only possible on an unexpected rollback
        raise QueueError("No se pudo persistir ni recuperar el trabajo fiscal activo")
    return existing


def enqueue_gre_ticket(db: Session, document: Any) -> FiscalJob:
    return enqueue(
        db,
        tenant_id=document.tenant_id,
        environment=document.environment,
        issuer_ruc=document.issuer_ruc,
        job_type=GRE_TICKET_JOB,
        entity_type=GRE_ENTITY,
        entity_id=document.id,
        payload={
            "document_id": document.id,
            "expected_ticket": document.ticket,
            "expected_tax_status": "PENDING",
            "expected_payload_hash": document.payload_hash,
        },
        priority=GRE_PRIORITY,
    )


def enqueue_annulment_ticket(db: Session, annulment: Any) -> FiscalJob:
    if not annulment.ticket or not annulment.xml_hash:
        raise QueueError("Ticket y hash XML son obligatorios para consultar una anulación")
    return enqueue(db, tenant_id=annulment.tenant_id, environment=annulment.environment,
        issuer_ruc=annulment.issuer_ruc, job_type=ANNULMENT_TICKET_JOB,
        entity_type=ANNULMENT_ENTITY, entity_id=annulment.id,
        payload={"annulment_id": annulment.id, "expected_ticket": annulment.ticket,
                 "expected_xml_hash": annulment.xml_hash}, priority=GRE_PRIORITY,
        correlation_id=annulment.correlation_id)


def enqueue_note_reconciliation(
    db: Session,
    *,
    note: Any,
    note_type: str,
) -> FiscalJob:
    if note_type not in ("credit", "debit"):
        raise QueueError("Tipo de nota no soportado")
    job_type = CREDIT_NOTE_JOB if note_type == "credit" else DEBIT_NOTE_JOB
    entity_type = CREDIT_NOTE_ENTITY if note_type == "credit" else DEBIT_NOTE_ENTITY
    return enqueue(
        db,
        tenant_id=note.tenant_id,
        environment=note.environment,
        issuer_ruc=note.issuer_ruc,
        job_type=job_type,
        entity_type=entity_type,
        entity_id=note.id,
        payload={
            "note_id": note.id,
            "expected_tax_status": "UNKNOWN",
            "expected_payload_hash": note.payload_hash,
        },
        priority=NOTE_PRIORITY,
    )


def enqueue_emission_reconciliation(db: Session, emission: Any) -> FiscalJob:
    """Enqueue a consultation-only recovery using immutable emission identity."""
    import hashlib
    import json

    if emission.document_type not in ("FACTURA", "BOLETA"):
        raise QueueError("Tipo de comprobante no soportado")
    payload = json.loads(emission.request_payload or "{}")
    issuer_ruc = str((payload.get("issuer") or {}).get("ruc") or "")
    if len(issuer_ruc) != 11 or not issuer_ruc.isdigit():
        raise QueueError("RUC emisor inválido en payload persistido")
    request_hash = hashlib.sha256((emission.request_payload or "").encode()).hexdigest()
    return enqueue(
        db,
        tenant_id=emission.tenant_id,
        environment=emission.environment,
        issuer_ruc=issuer_ruc,
        job_type=INVOICE_JOB if emission.document_type == "FACTURA" else RECEIPT_JOB,
        entity_type=EMISSION_ENTITY,
        entity_id=emission.id,
        payload={
            "emission_id": emission.id,
            "document_type": emission.document_type,
            "series": emission.document_series,
            "number": emission.document_number,
            "issuer_ruc": issuer_ruc,
            "environment": emission.environment,
            "expected_request_hash": request_hash,
        },
        priority=NOTE_PRIORITY,
    )


def enqueue_external_document_reconciliation(db: Session, record: Any) -> FiscalJob:
    """Consult an ambiguous public-API document; payload intentionally has no emit instruction."""
    if record.tax_status != "UNKNOWN" or not record.adapter_payload_json:
        raise QueueError("Solo se concilian documentos externos UNKNOWN con payload persistido")
    return enqueue(db, tenant_id=record.tenant_id, environment=record.environment,
        issuer_ruc=record.issuer_ruc, job_type=EXTERNAL_DOCUMENT_JOB,
        entity_type=EXTERNAL_DOCUMENT_ENTITY, entity_id=record.id,
        payload={"request_id": record.id, "expected_payload_hash": record.payload_hash,
                 "sunat_type": record.sunat_type, "series": record.series, "number": record.number},
        priority=NOTE_PRIORITY)


def get_job(db: Session, job_id: str) -> FiscalJob | None:
    return db.get(FiscalJob, job_id)


def get_active_job(
    db: Session,
    *,
    tenant_id: str,
    job_type: str,
    entity_type: str,
    entity_id: str,
) -> FiscalJob | None:
    return db.scalar(
        select(FiscalJob)
        .where(
            FiscalJob.tenant_id == tenant_id,
            FiscalJob.job_type == job_type,
            FiscalJob.entity_type == entity_type,
            FiscalJob.entity_id == entity_id,
            FiscalJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .order_by(FiscalJob.created_at.desc())
        .limit(1)
    )


def claim_jobs(
    db: Session,
    *,
    instance_id: str,
    limit: int = 1,
    lease_seconds: int = 60,
    tenant_id: str | None = None,
) -> list[FiscalJob]:
    """Atomically claim available jobs without holding locks during HTTP."""
    if limit < 1:
        return []
    if lease_seconds < 1:
        raise QueueError("El lease debe ser positivo")

    conditions = [
        FiscalJob.status.in_(("PENDING", "RETRY_WAIT")),
        FiscalJob.available_at <= _now(),
        (FiscalJob.locked_until.is_(None)) | (FiscalJob.locked_until < _now()),
        FiscalJob.attempt_count < FiscalJob.max_attempts,
    ]
    if tenant_id:
        conditions.append(FiscalJob.tenant_id == tenant_id)

    candidate_ids = (
        select(FiscalJob.id)
        .where(*conditions)
        .order_by(FiscalJob.priority.desc(), FiscalJob.available_at, FiscalJob.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
        .subquery()
    )
    now = _now()
    statement = (
        update(FiscalJob)
        .where(FiscalJob.id.in_(select(candidate_ids.c.id)))
        .values(
            status="RUNNING",
            locked_by=instance_id,
            locked_at=now,
            locked_until=now + timedelta(seconds=lease_seconds),
            attempt_count=FiscalJob.attempt_count + 1,
            updated_at=now,
        )
        .returning(FiscalJob.id)
        .execution_options(synchronize_session=False)
    )
    claimed_ids = list(db.scalars(statement))
    if not claimed_ids:
        return []
    db.expire_all()
    jobs = list(
        db.scalars(
            select(FiscalJob)
            .where(FiscalJob.id.in_(claimed_ids))
            .order_by(
                FiscalJob.priority.desc(),
                FiscalJob.available_at,
                FiscalJob.created_at,
            )
        )
    )
    for job in jobs:
        db.add(
            FiscalJobAttempt(
                job_id=job.id,
                attempt_number=job.attempt_count,
                instance_id=instance_id,
                started_at=job.locked_at or now,
                correlation_id=job.correlation_id,
            )
        )
    db.flush()
    return jobs


def heartbeat(
    db: Session,
    *,
    job_id: str,
    instance_id: str,
    lease_seconds: int = 60,
) -> bool:
    if lease_seconds < 1:
        raise QueueError("El lease debe ser positivo")
    now = _now()
    result = db.execute(
        update(FiscalJob)
        .where(
            FiscalJob.id == job_id,
            FiscalJob.status == "RUNNING",
            FiscalJob.locked_by == instance_id,
            FiscalJob.locked_until.is_not(None),
            FiscalJob.locked_until > now,
        )
        .values(
            locked_until=now + timedelta(seconds=lease_seconds),
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    db.flush()
    return bool(result.rowcount)


def _locked_job(
    db: Session, *, job_id: str, instance_id: str | None
) -> FiscalJob | None:
    job = db.scalar(
        select(FiscalJob).where(FiscalJob.id == job_id).with_for_update()
    )
    if job is None:
        return None
    if job.status != "RUNNING":
        return None
    if instance_id is not None and job.locked_by != instance_id:
        return None
    if job.locked_until is None or job.locked_until <= _now():
        return None
    return job


def _finish_attempt(
    db: Session,
    *,
    job: FiscalJob,
    instance_id: str | None,
    outcome: str,
    error_code: str | None = None,
    error_message: str | None = None,
    next_attempt_at: datetime | None = None,
    retry_after_seconds: int | None = None,
) -> None:
    statement = (
        select(FiscalJobAttempt)
        .where(
            FiscalJobAttempt.job_id == job.id,
            FiscalJobAttempt.finished_at.is_(None),
        )
        .order_by(FiscalJobAttempt.started_at.desc())
        .limit(1)
        .with_for_update()
    )
    attempt = db.scalar(statement)
    if attempt is None:
        return
    if instance_id is not None and attempt.instance_id != instance_id:
        return
    attempt.finished_at = _now()
    attempt.outcome = outcome
    attempt.error_code = error_code
    attempt.error_message = error_message
    attempt.next_attempt_at = next_attempt_at
    attempt.retry_after_seconds = retry_after_seconds


def complete(
    db: Session,
    *,
    job_id: str,
    instance_id: str,
    reason_code: str | None = None,
) -> FiscalJob | None:
    job = _locked_job(db, job_id=job_id, instance_id=instance_id)
    if job is None:
        return None
    now = _now()
    job.status = "COMPLETED"
    job.completed_at = now
    job.updated_at = now
    job.locked_by = None
    job.locked_at = None
    job.locked_until = None
    job.last_error_code = reason_code
    job.last_error_message = None
    _finish_attempt(
        db,
        job=job,
        instance_id=instance_id,
        outcome="completed",
        error_code=reason_code,
    )
    db.flush()
    return job


def retry(
    db: Session,
    *,
    job_id: str,
    instance_id: str,
    retry_after_seconds: int,
    reason_code: str,
    error_message: str | None = None,
) -> FiscalJob | None:
    job = _locked_job(db, job_id=job_id, instance_id=instance_id)
    if job is None:
        return None
    delay = max(int(retry_after_seconds), 1)
    now = _now()
    next_attempt = now + timedelta(seconds=delay)
    exhausted = job.attempt_count >= job.max_attempts
    job.status = "MANUAL_REVIEW" if exhausted else "RETRY_WAIT"
    job.available_at = next_attempt
    job.updated_at = now
    job.locked_by = None
    job.locked_at = None
    job.locked_until = None
    job.last_error_code = reason_code
    job.last_error_message = error_message
    _finish_attempt(
        db,
        job=job,
        instance_id=instance_id,
        outcome="manual_review" if exhausted else "retry",
        error_code=reason_code,
        error_message=error_message,
        next_attempt_at=None if exhausted else next_attempt,
        retry_after_seconds=delay,
    )
    db.flush()
    return job


def manual_review(
    db: Session,
    *,
    job_id: str,
    instance_id: str | None,
    reason_code: str,
    error_message: str | None = None,
) -> FiscalJob | None:
    job = _locked_job(db, job_id=job_id, instance_id=instance_id)
    if job is None:
        return None
    now = _now()
    job.status = "MANUAL_REVIEW"
    job.updated_at = now
    job.locked_by = None
    job.locked_at = None
    job.locked_until = None
    job.last_error_code = reason_code
    job.last_error_message = error_message
    _finish_attempt(
        db,
        job=job,
        instance_id=instance_id,
        outcome="manual_review",
        error_code=reason_code,
        error_message=error_message,
    )
    db.flush()
    return job


def cancel(
    db: Session,
    *,
    job_id: str,
    reason_code: str = "CANCELLED",
    error_message: str | None = None,
) -> FiscalJob | None:
    job = db.scalar(
        select(FiscalJob).where(FiscalJob.id == job_id).with_for_update()
    )
    if job is None or job.status not in ACTIVE_JOB_STATUSES:
        return job
    now = _now()
    job.status = "CANCELLED"
    job.updated_at = now
    job.locked_by = None
    job.locked_at = None
    job.locked_until = None
    job.last_error_code = reason_code
    job.last_error_message = error_message
    _finish_attempt(
        db,
        job=job,
        instance_id=None,
        outcome="cancelled",
        error_code=reason_code,
        error_message=error_message,
    )
    db.flush()
    return job


def release_claim(
    db: Session,
    *,
    job_id: str,
    instance_id: str,
    reason_code: str = "IDENTITY_BUSY",
) -> bool:
    """Return a claimed job without consuming an attempt."""
    job = _locked_job(db, job_id=job_id, instance_id=instance_id)
    if job is None:
        return False
    now = _now()
    job.status = "PENDING"
    job.attempt_count = max(job.attempt_count - 1, 0)
    job.available_at = now
    job.locked_by = None
    job.locked_at = None
    job.locked_until = None
    job.updated_at = now
    job.last_error_code = reason_code
    _finish_attempt(
        db,
        job=job,
        instance_id=instance_id,
        outcome="released",
        error_code=reason_code,
    )
    db.flush()
    return True


def recover_expired_leases(
    db: Session, *, limit: int = 100
) -> list[FiscalJob]:
    if limit < 1:
        return []
    now = _now()
    jobs = list(
        db.scalars(
            select(FiscalJob)
            .where(
                FiscalJob.status == "RUNNING",
                (FiscalJob.locked_until.is_(None))
                | (FiscalJob.locked_until < now),
            )
            .order_by(FiscalJob.locked_until)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for job in jobs:
        job.status = (
            "MANUAL_REVIEW"
            if job.attempt_count >= job.max_attempts
            else "RETRY_WAIT"
        )
        job.available_at = now
        job.locked_by = None
        job.locked_at = None
        job.locked_until = None
        job.updated_at = now
        job.last_error_code = "LEASE_EXPIRED"
        job.last_error_message = "El worker no renovó el lease a tiempo."
        _finish_attempt(
            db,
            job=job,
            instance_id=None,
            outcome="lease_expired",
            error_code="LEASE_EXPIRED",
        )
    db.flush()
    return jobs


def history(db: Session, job_id: str) -> list[FiscalJobAttempt]:
    return list(
        db.scalars(
            select(FiscalJobAttempt)
            .where(FiscalJobAttempt.job_id == job_id)
            .order_by(FiscalJobAttempt.started_at, FiscalJobAttempt.created_at)
        )
    )
