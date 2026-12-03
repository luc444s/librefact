from __future__ import annotations

import inspect
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from plugins.fiscal_queue.backend.services import executor, queue
from plugins.ventas.facturacion.backend.credit_notes import service as credit_note_service
from plugins.ventas.facturacion.backend.debit_notes import service as debit_note_service
from plugins.ventas.facturacion.backend.models import FiscalCreditNote, FiscalDebitNote


def _create_credit_note(db, tenant_id: str, *, payload_hash: str = "b" * 64):
    emission_id = str(uuid.uuid4())
    db.execute(
        text("INSERT INTO fiscal_emissions (id) VALUES (:id)"), {"id": emission_id}
    )
    note = FiscalCreditNote(
        tenant_id=tenant_id,
        affected_emission_id=emission_id,
        environment="BETA",
        issuer_ruc="20123456789",
        document_type="07",
        series="FC01",
        number=1,
        currency="PEN",
        reason_code="01",
        reason="ANULACION",
        affected_document_type="01",
        affected_series="F001",
        affected_number=1,
        total=Decimal("118.00"),
        mechanism="FULL_REVERSAL",
        catalog_version="09-v1",
        monetary_effect=Decimal("118.00"),
        taxable_effect=Decimal("100.00"),
        igv_effect=Decimal("18.00"),
        snapshot_json="{}",
        payload_hash=payload_hash,
        idempotency_key="credit-" + uuid.uuid4().hex,
        transport_status="UNKNOWN",
        tax_status="UNKNOWN",
    )
    db.add(note)
    db.flush()
    return note


def _create_debit_note(db, tenant_id: str, *, payload_hash: str = "c" * 64):
    emission_id = str(uuid.uuid4())
    db.execute(
        text("INSERT INTO fiscal_emissions (id) VALUES (:id)"), {"id": emission_id}
    )
    note = FiscalDebitNote(
        tenant_id=tenant_id,
        affected_emission_id=emission_id,
        environment="BETA",
        issuer_ruc="20123456789",
        document_type="08",
        series="FD01",
        number=1,
        currency="PEN",
        reason_code="01",
        reason="INTERESES",
        affected_document_type="01",
        affected_series="F001",
        affected_number=1,
        total=Decimal("118.00"),
        taxable=Decimal("100.00"),
        igv=Decimal("18.00"),
        mechanism="FULL_REVERSAL",
        catalog_version="10-v1",
        snapshot_json="{}",
        payload_hash=payload_hash,
        idempotency_key="debit-" + uuid.uuid4().hex,
        transport_status="UNKNOWN",
        tax_status="UNKNOWN",
    )
    db.add(note)
    db.flush()
    return note


def _enqueue_note(db, note, *, note_type: str, expected_hash: str | None = None):
    job_type = (
        queue.CREDIT_NOTE_JOB if note_type == "credit" else queue.DEBIT_NOTE_JOB
    )
    entity_type = (
        queue.CREDIT_NOTE_ENTITY if note_type == "credit" else queue.DEBIT_NOTE_ENTITY
    )
    return queue.enqueue(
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
            "expected_payload_hash": expected_hash or note.payload_hash,
        },
    )


def _claim(db):
    db.commit()
    claimed = queue.claim_jobs(db, instance_id="worker-a", limit=1)
    db.commit()
    assert claimed
    return claimed[0]


def test_credit_note_job_reconciles_and_never_emits(db, tenant_id, monkeypatch):
    note = _create_credit_note(db, tenant_id)
    _enqueue_note(db, note, note_type="credit")
    job = _claim(db)
    calls = {"reconcile": 0, "emit": 0}

    def reconcile(db_session, note_tenant, note_id):
        calls["reconcile"] += 1
        note.tax_status = "ACCEPTED"
        note.transport_status = "DELIVERED"
        return note

    monkeypatch.setattr(credit_note_service, "reconcile", reconcile)
    monkeypatch.setattr(
        credit_note_service.adapter_client,
        "emit_document",
        lambda payload: calls.__setitem__("emit", calls["emit"] + 1),
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "completed"
    assert outcome.reason_code == "CREDIT_NOTE_ACCEPTED"
    assert calls == {"reconcile": 1, "emit": 0}
    assert "emit_document" not in inspect.getsource(executor)


def test_credit_note_uncertainty_returns_retry(db, tenant_id, monkeypatch):
    note = _create_credit_note(db, tenant_id)
    _enqueue_note(db, note, note_type="credit")
    job = _claim(db)
    monkeypatch.setattr(
        credit_note_service,
        "reconcile",
        lambda db_session, note_tenant, note_id: note,
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "retry"
    assert outcome.reason_code == "CREDIT_NOTE_UNCERTAIN"


def test_debit_note_final_state_completes(db, tenant_id, monkeypatch):
    note = _create_debit_note(db, tenant_id)
    _enqueue_note(db, note, note_type="debit")
    job = _claim(db)

    def reconcile(db_session, note_tenant, note_id):
        note.tax_status = "REJECTED"
        note.transport_status = "FAILED"
        return note

    monkeypatch.setattr(debit_note_service, "reconcile", reconcile)

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "completed"
    assert outcome.reason_code == "DEBIT_NOTE_REJECTED"


def test_note_identity_mismatch_goes_to_manual_review(db, tenant_id, monkeypatch):
    note = _create_credit_note(db, tenant_id)
    _enqueue_note(db, note, note_type="credit", expected_hash="d" * 64)
    job = _claim(db)
    called = []
    monkeypatch.setattr(
        credit_note_service,
        "reconcile",
        lambda *args: called.append(args),
    )

    outcome = executor.execute(db, job=job, instance_id="worker-a")
    db.commit()

    assert outcome.outcome == "manual_review"
    assert outcome.reason_code == "CREDIT_NOTE_IDENTITY_MISMATCH"
    assert called == []


def test_note_create_schedules_unknown_state_in_same_transaction():
    credit_source = inspect.getsource(credit_note_service.create)
    debit_source = inspect.getsource(debit_note_service.create)

    assert 'if note.tax_status == "UNKNOWN":' in credit_source
    assert "enqueue_note_reconciliation(db, note=note, note_type=\"credit\")" in credit_source
    assert 'if note.tax_status=="UNKNOWN":' in debit_source
    assert 'enqueue_note_reconciliation(db,note=note,note_type="debit")' in debit_source


def test_enqueue_note_rejects_unknown_note_kind():
    with pytest.raises(queue.QueueError):
        queue.enqueue_note_reconciliation(object(), note=object(), note_type="other")
