from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from plugins.fiscal_queue.backend.models import (
    FiscalJob,
    FiscalJobAttempt,
)
from plugins.fiscal_queue.backend.services import queue
from plugins.fiscal_queue.tests.conftest import (
    FISCAL_QUEUE_MIGRATION_PATH,
    load_migration,
)


def _enqueue(db, tenant_id: str, entity_id: str = "entity-1", **kwargs) -> FiscalJob:
    return queue.enqueue(
        db,
        tenant_id=tenant_id,
        environment="BETA",
        issuer_ruc="20123456789",
        job_type=queue.GRE_TICKET_JOB,
        entity_type=queue.GRE_ENTITY,
        entity_id=entity_id,
        payload={
            "document_id": entity_id,
            "expected_ticket": "TICKET-1",
            "expected_tax_status": "PENDING",
            "expected_payload_hash": "a" * 64,
        },
        **kwargs,
    )


def test_migration_has_active_index_and_constraints(db):
    index = db.execute(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = current_schema() "
            "AND indexname = 'uq_fiscal_jobs_active'"
        )
    ).scalar_one()
    assert "UNIQUE INDEX" in index
    assert "status" in index and "PENDING" in index

    constraints = set(
        db.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid IN ('fiscal_jobs'::regclass, "
                "'fiscal_job_attempts'::regclass)"
            )
        ).scalars()
    )
    assert "ck_fiscal_jobs_status" in constraints
    assert "ck_fiscal_jobs_type" in constraints
    assert "ck_fiscal_jobs_environment" in constraints
    assert "ck_fiscal_job_attempts_outcome" in constraints


def test_downgrade_fails_closed_with_history(db, tenant_id):
    _enqueue(db, tenant_id)
    db.commit()
    migration = load_migration(
        FISCAL_QUEUE_MIGRATION_PATH, "fiscal_queue_migration_downgrade"
    )
    with pytest.raises(RuntimeError):
        migration.downgrade(db)


def test_repeated_enqueue_produces_one_active_job(db, tenant_id):
    first = _enqueue(db, tenant_id)
    second = _enqueue(db, tenant_id)
    db.commit()
    assert first.id == second.id
    assert db.execute(text("SELECT count(*) FROM fiscal_jobs")).scalar() == 1


def test_database_partial_unique_index_blocks_duplicate_active_job(db, tenant_id):
    job = _enqueue(db, tenant_id)
    db.commit()
    duplicate = FiscalJob(
        tenant_id=job.tenant_id,
        environment=job.environment,
        issuer_ruc=job.issuer_ruc,
        job_type=job.job_type,
        entity_type=job.entity_type,
        entity_id=job.entity_id,
        deduplication_key=job.deduplication_key,
        payload_json=job.payload_json,
        status="PENDING",
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_two_claimers_do_not_get_the_same_job(session_factory, tenant_id):
    with session_factory() as setup:
        _enqueue(setup, tenant_id, "entity-a")
        _enqueue(setup, tenant_id, "entity-b")
        setup.commit()

    ids: list[str] = []
    barrier = threading.Barrier(2)
    lock = threading.Lock()

    def claim(instance_id: str) -> None:
        with session_factory() as session:
            barrier.wait(timeout=10)
            jobs = queue.claim_jobs(
                session, instance_id=instance_id, limit=1, lease_seconds=60
            )
            session.commit()
            with lock:
                ids.extend(job.id for job in jobs)

    threads = [
        threading.Thread(target=claim, args=("worker-a",)),
        threading.Thread(target=claim, args=("worker-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(ids) == 2
    assert len(set(ids)) == 2


def test_expired_lease_is_recoverable_and_keeps_history(db, session_factory, tenant_id):
    job = _enqueue(db, tenant_id)
    db.commit()
    claimed = queue.claim_jobs(db, instance_id="worker-a", limit=1, lease_seconds=60)
    db.commit()
    assert claimed[0].attempt_count == 1

    db.execute(
        text(
            "UPDATE fiscal_jobs SET locked_until = now() - interval '5 seconds' "
            "WHERE id = :id"
        ),
        {"id": job.id},
    )
    db.commit()

    recovered = queue.recover_expired_leases(db)
    db.commit()
    assert [item.id for item in recovered] == [job.id]

    with session_factory() as second:
        again = queue.claim_jobs(
            second, instance_id="worker-b", limit=1, lease_seconds=60
        )
        second.commit()
        assert again and again[0].id == job.id
        assert again[0].attempt_count == 2

    attempts = queue.history(db, job.id)
    assert [attempt.outcome for attempt in attempts] == ["lease_expired", None]
    assert attempts[0].error_code == "LEASE_EXPIRED"


def test_claim_requires_available_time_and_owner_for_completion(db, tenant_id):
    future = datetime.now(UTC) + timedelta(minutes=5)
    job = _enqueue(db, tenant_id, available_at=future)
    db.commit()
    assert queue.claim_jobs(db, instance_id="worker-a", limit=1) == []

    db.execute(
        text("UPDATE fiscal_jobs SET available_at = now() WHERE id = :id"),
        {"id": job.id},
    )
    db.commit()
    claimed = queue.claim_jobs(db, instance_id="worker-a", limit=1)
    db.commit()
    assert claimed

    assert queue.complete(db, job_id=job.id, instance_id="worker-b") is None
    completed = queue.complete(db, job_id=job.id, instance_id="worker-a")
    db.commit()
    assert completed is not None and completed.status == "COMPLETED"


def test_retry_moves_exhausted_job_to_manual_review(db, tenant_id):
    job = _enqueue(db, tenant_id, max_attempts=1)
    db.commit()
    queue.claim_jobs(db, instance_id="worker-a", limit=1, lease_seconds=60)
    db.commit()

    retried = queue.retry(
        db,
        job_id=job.id,
        instance_id="worker-a",
        retry_after_seconds=15,
        reason_code="SUNAT_PROCESSING",
    )
    db.commit()

    assert retried is not None
    assert retried.status == "MANUAL_REVIEW"
    attempt = db.scalar(
        select(FiscalJobAttempt)
        .where(FiscalJobAttempt.job_id == job.id)
        .order_by(FiscalJobAttempt.started_at.desc())
        .limit(1)
    )
    assert attempt.outcome == "manual_review"
