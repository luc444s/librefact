from __future__ import annotations

import json
import uuid

import pytest

from plugins.fiscal_queue.backend.models import FiscalJob
from plugins.fiscal_queue.backend.services import executor, queue, sweeper
from plugins.gre.backend.models import GreDocument
from plugins.gre.backend.services import artifacts, documents, series
from plugins.gre.tests.helpers import despatch_request, emit_result, status_result
from plugins.gre.tests.conftest import ReadyClient


def _create_gre_document(
    db,
    *,
    tenant_id: str,
    ticket: str | None = "TICKET-1",
    tax_status: str = "PENDING",
    transport_status: str = "SENT",
    payload_hash: str = "a" * 64,
) -> GreDocument:
    document = GreDocument(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        environment="BETA",
        issuer_ruc="20123456789",
        document_type="09",
        series="T001",
        number=1,
        doc_status="ISSUED",
        transport_status=transport_status,
        tax_status=tax_status,
        idempotency_key="idem-" + uuid.uuid4().hex,
        snapshot_json="{}",
        payload_hash=payload_hash,
        ticket=ticket,
        response_json=json.dumps({"ticket": ticket}) if ticket else "{}",
    )
    db.add(document)
    db.flush()
    return document


def _claim_gre_job(db, document: GreDocument, *, instance: str = "worker-a") -> FiscalJob:
    job = queue.enqueue_gre_ticket(db, document)
    db.commit()
    claimed = queue.claim_jobs(db, instance_id=instance, limit=1, lease_seconds=60)
    db.commit()
    assert len(claimed) == 1 and claimed[0].id == job.id
    return claimed[0]


@pytest.fixture()
def artifact_root(tmp_path, monkeypatch):
    root = tmp_path / "storage" / "sunat"
    monkeypatch.setattr(artifacts, "ROOT", root)
    return root


def test_code_98_returns_retry_without_resending(db, tenant_id, monkeypatch):
    document = _create_gre_document(db, tenant_id=tenant_id)
    job = _claim_gre_job(db, document)
    emitted = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: emitted.append(payload) or emit_result(),
    )
    monkeypatch.setattr(
        documents.adapter_client,
        "despatch_status",
        lambda payload, **_: status_result("98"),
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "retry"
    assert outcome.reason_code == "SUNAT_PROCESSING"
    assert outcome.retry_after_seconds == 15
    assert emitted == []
    refreshed = db.get(GreDocument, document.id)
    assert refreshed is not None
    assert refreshed.tax_status == "PENDING"
    assert refreshed.transport_status == "SENT"


@pytest.mark.parametrize(
    ("code", "expected_status", "expected_reason"),
    [
        ("0", "ACCEPTED", "SUNAT_ACCEPTED"),
        ("99", "REJECTED", "SUNAT_REJECTED"),
    ],
)
def test_final_sunat_codes_complete(
    db, tenant_id, monkeypatch, artifact_root, code, expected_status, expected_reason
):
    document = _create_gre_document(db, tenant_id=tenant_id)
    job = _claim_gre_job(db, document)
    monkeypatch.setattr(
        documents.adapter_client,
        "despatch_status",
        lambda payload, **_: status_result(code),
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "completed"
    assert outcome.reason_code == expected_reason
    refreshed = db.get(GreDocument, document.id)
    assert refreshed is not None
    assert refreshed.tax_status == expected_status
    if code == "0":
        assert refreshed.cdr_path


def test_identity_mismatch_goes_to_manual_review_without_consulting_sunat(
    db, tenant_id, monkeypatch
):
    document = _create_gre_document(db, tenant_id=tenant_id)
    job = queue.enqueue(
        db,
        tenant_id=tenant_id,
        environment="BETA",
        issuer_ruc="20123456789",
        job_type=queue.GRE_TICKET_JOB,
        entity_type=queue.GRE_ENTITY,
        entity_id=document.id,
        payload={
            "document_id": document.id,
            "expected_ticket": "OTHER-TICKET",
            "expected_tax_status": "PENDING",
            "expected_payload_hash": document.payload_hash,
        },
    )
    db.commit()
    claimed = queue.claim_jobs(db, instance_id="worker-a", limit=1)
    db.commit()
    calls = []
    monkeypatch.setattr(
        documents.adapter_client,
        "despatch_status",
        lambda payload, **_: calls.append(payload) or status_result("0"),
    )

    outcome = executor.execute(db, job=claimed[0], instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "manual_review"
    assert outcome.reason_code == "GRE_IDENTITY_MISMATCH"
    assert calls == []


def test_tenant_mismatch_never_reads_other_tenant(db, tenant_id, second_tenant_id):
    foreign = _create_gre_document(db, tenant_id=second_tenant_id)
    job = queue.enqueue(
        db,
        tenant_id=tenant_id,
        environment="BETA",
        issuer_ruc="20123456789",
        job_type=queue.GRE_TICKET_JOB,
        entity_type=queue.GRE_ENTITY,
        entity_id=foreign.id,
        payload={
            "document_id": foreign.id,
            "expected_ticket": foreign.ticket,
            "expected_tax_status": "PENDING",
            "expected_payload_hash": foreign.payload_hash,
        },
    )
    db.commit()
    claimed = queue.claim_jobs(db, instance_id="worker-a", limit=1)
    db.commit()

    outcome = executor.execute(db, job=claimed[0], instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "manual_review"
    assert outcome.reason_code == "DOCUMENT_NOT_FOUND"
    assert db.get(GreDocument, foreign.id).tax_status == "PENDING"


def test_final_document_completes_without_consulting(db, tenant_id, monkeypatch):
    document = _create_gre_document(
        db, tenant_id=tenant_id, tax_status="ACCEPTED", transport_status="DELIVERED"
    )
    job = _claim_gre_job(db, document)
    calls = []
    monkeypatch.setattr(
        documents.adapter_client,
        "despatch_status",
        lambda payload, **_: calls.append(payload) or status_result("0"),
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "completed"
    assert outcome.reason_code == "ALREADY_FINAL"
    assert calls == []


def test_sweeper_rebuilds_missing_job_without_duplicate(db, tenant_id):
    _create_gre_document(db, tenant_id=tenant_id)
    db.commit()

    assert sweeper.enqueue_pending_gre_jobs(db) == 1
    db.commit()
    assert sweeper.enqueue_pending_gre_jobs(db) == 0
    db.commit()

    assert db.query(FiscalJob).filter(FiscalJob.status == "PENDING").count() == 1


def test_sweeper_ignores_final_documents(db, tenant_id):
    _create_gre_document(db, tenant_id=tenant_id, tax_status="ACCEPTED")
    db.commit()
    assert sweeper.enqueue_pending_gre_jobs(db) == 0


def test_emit_without_ticket_does_not_enqueue(db, tenant_id):
    document = _create_gre_document(db, tenant_id=tenant_id, ticket=None)
    documents._apply_emit_result(
        db, document, {"success": False, "ticket": None, "errors": ["TIMEOUT"]}
    )
    db.flush()

    assert db.query(FiscalJob).filter(FiscalJob.entity_id == document.id).count() == 0


def test_gre_emit_enqueues_in_same_transaction_and_rollback_removes_both(
    session_factory, certificate, monkeypatch, tmp_path
):
    from sqlalchemy import text

    monkeypatch.setattr(artifacts, "ROOT", tmp_path / "storage" / "sunat")
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: emit_result(),
    )
    with session_factory() as setup:
        series.create_series(
            setup,
            tenant_id=certificate["tenant_id"],
            environment_value="BETA",
            document_type="09",
            series="T001",
        )
        setup.commit()

    with session_factory() as session:
        document = documents.create_document(
            session,
            tenant_id=certificate["tenant_id"],
            idempotency_key="transactional-emit",
            request=despatch_request(),
            emit=True,
            preflight_client=ReadyClient(),
        )
        session.flush()
        assert document.ticket
        assert session.execute(text("SELECT count(*) FROM fiscal_jobs")).scalar() == 1
        session.rollback()

    with session_factory() as verification:
        assert (
            verification.execute(text("SELECT count(*) FROM gre_documents")).scalar()
            == 0
        )
        assert (
            verification.execute(text("SELECT count(*) FROM fiscal_jobs")).scalar()
            == 0
        )
