from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text

from plugins.fiscal_queue.backend.services import queue
from plugins.fiscal_queue.tests.conftest import (  # noqa: F401
    db,
    db_engine,
    second_tenant_id,
    session_factory,
    tenant_id,
)


@pytest.fixture()
def emission_db(db):
    db.execute(text("DROP TABLE fiscal_emissions CASCADE"))
    db.execute(text("""
        CREATE TABLE fiscal_emissions (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
            document_type VARCHAR(20) NOT NULL,
            document_series VARCHAR(4) NOT NULL,
            document_number INTEGER NOT NULL,
            status VARCHAR(20) NOT NULL,
            environment VARCHAR(16) NOT NULL,
            request_payload TEXT NOT NULL
        )
    """))
    db.commit()
    return db


def _insert_emission(db, tenant_id: str, *, doc_type: str = "FACTURA", number: int = 1):
    emission_id = str(uuid4())
    payload = json.dumps({
        "issuer": {"ruc": "20123456789"},
        "document": {"type": "factura" if doc_type == "FACTURA" else "boleta", "serie": "F001", "number": number},
    }, sort_keys=True)
    db.execute(text("""
        INSERT INTO fiscal_emissions
        (id, tenant_id, document_type, document_series, document_number, status, environment, request_payload)
        VALUES (:id, :tenant, :type, 'F001', :number, 'SENDING', 'BETA', :payload)
    """), {"id": emission_id, "tenant": tenant_id, "type": doc_type, "number": number, "payload": payload})
    return SimpleNamespace(id=emission_id, tenant_id=tenant_id, document_type=doc_type, document_series="F001", document_number=number, status="UNKNOWN", environment="BETA", request_payload=payload)


def _transition_and_enqueue(db, emission):
    db.execute(text("UPDATE fiscal_emissions SET status='UNKNOWN' WHERE id=:id AND tenant_id=:tenant"), {"id": emission.id, "tenant": emission.tenant_id})
    return queue.enqueue_emission_reconciliation(db, emission)


def test_unknown_transition_and_enqueue_commit_together_and_deduplicate(emission_db, tenant_id):
    emission = _insert_emission(emission_db, tenant_id)
    first = _transition_and_enqueue(emission_db, emission)
    second = queue.enqueue_emission_reconciliation(emission_db, emission)
    emission_db.commit()

    assert first.id == second.id
    assert emission_db.execute(text("SELECT status FROM fiscal_emissions WHERE id=:id"), {"id": emission.id}).scalar_one() == "UNKNOWN"
    assert emission_db.execute(text("SELECT count(*) FROM fiscal_jobs WHERE entity_id=:id"), {"id": emission.id}).scalar_one() == 1


def test_unknown_transition_and_enqueue_rollback_together(emission_db, tenant_id):
    emission = _insert_emission(emission_db, tenant_id, number=2)
    emission_db.commit()
    _transition_and_enqueue(emission_db, emission)
    emission_db.rollback()

    assert emission_db.execute(text("SELECT status FROM fiscal_emissions WHERE id=:id"), {"id": emission.id}).scalar_one() == "SENDING"
    assert emission_db.execute(text("SELECT count(*) FROM fiscal_jobs WHERE entity_id=:id"), {"id": emission.id}).scalar_one() == 0


def test_reconciliation_job_is_tenant_isolated(emission_db, tenant_id, second_tenant_id):
    first = _insert_emission(emission_db, tenant_id, number=3)
    second = _insert_emission(emission_db, second_tenant_id, number=3)
    first_job = _transition_and_enqueue(emission_db, first)
    second_job = _transition_and_enqueue(emission_db, second)
    emission_db.commit()

    assert first_job.id != second_job.id
    assert queue.get_active_job(emission_db, tenant_id=second_tenant_id, job_type=queue.INVOICE_JOB, entity_type=queue.EMISSION_ENTITY, entity_id=first.id) is None
    assert queue.get_active_job(emission_db, tenant_id=tenant_id, job_type=queue.INVOICE_JOB, entity_type=queue.EMISSION_ENTITY, entity_id=first.id).id == first_job.id
