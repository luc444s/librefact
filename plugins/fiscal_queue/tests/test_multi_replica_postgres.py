from __future__ import annotations

import threading

from sqlalchemy import text

from plugins.fiscal_queue.backend.services import queue


def _job(db, tenant_id: str, entity: str, ruc: str = "20123456789"):
    return queue.enqueue(
        db,
        tenant_id=tenant_id,
        environment="BETA",
        issuer_ruc=ruc,
        job_type=queue.GRE_TICKET_JOB,
        entity_type=queue.GRE_ENTITY,
        entity_id=entity,
        payload={"document_id": entity},
    )


def test_two_replicas_claim_once_and_recover_expired_lease(session_factory, tenant_id):
    with session_factory() as setup:
        job = _job(setup, tenant_id, "multi-replica")
        setup.commit()
        job_id = job.id

    barrier = threading.Barrier(2)
    claims: list[tuple[str, str]] = []
    guard = threading.Lock()

    def claim(instance: str):
        with session_factory() as db:
            barrier.wait(timeout=10)
            rows = queue.claim_jobs(db, instance_id=instance, limit=1, lease_seconds=30)
            db.commit()
            with guard:
                claims.extend((instance, row.id) for row in rows)

    threads = [threading.Thread(target=claim, args=(name,)) for name in ("replica-a", "replica-b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
        assert not thread.is_alive()

    assert len(claims) == 1
    assert claims[0][1] == job_id

    with session_factory() as db:
        db.execute(text("UPDATE fiscal_jobs SET locked_until=now()-interval '1 second' WHERE id=:id"), {"id": job_id})
        recovered = queue.recover_expired_leases(db)
        db.commit()
        assert [row.id for row in recovered] == [job_id]
        again = queue.claim_jobs(db, instance_id="replica-recovery", limit=1)
        db.commit()
        assert [row.id for row in again] == [job_id]


def test_postgres_identity_lock_limits_same_identity_and_allows_other_tenant(session_factory, tenant_id, second_tenant_id):
    identity = f"{tenant_id}:20123456789:BETA"
    other = f"{second_tenant_id}:20123456789:BETA"
    with session_factory() as first, session_factory() as second:
        assert first.execute(text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": identity}).scalar() is True
        assert second.execute(text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": identity}).scalar() is False
        assert second.execute(text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": other}).scalar() is True
        first.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": identity})
        second.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": other})
