from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.gre.backend.errors import (
    GreAdapterTimeout,
    GreConflict,
    GreNotFound,
    GreNotReady,
)
from plugins.gre.backend.models import GreSeries
from plugins.gre.backend.services import artifacts, documents, series
from plugins.gre.tests.conftest import ReadyClient
from plugins.gre.tests.helpers import despatch_request, emit_result, status_result


@pytest.fixture()
def document_root(tmp_path, monkeypatch):
    root = tmp_path / "storage" / "sunat" / "gre"
    monkeypatch.setattr(artifacts, "ROOT", root)
    return root


def _series(db, tenant_id):
    series.create_series(
        db,
        tenant_id=tenant_id,
        environment_value="BETA",
        document_type="09",
        series="T001",
    )


def _second_certificate(db, tenant_id):
    now = datetime.now(UTC)
    db.add(
        ConfigSunatCertificate(
            tenant_id=tenant_id,
            ruc="20987654321",
            subject="CN=SECOND",
            issuer="CN=CA",
            serial="02",
            not_before=now - timedelta(days=1),
            not_after=now + timedelta(days=30),
            fingerprint_sha256="b" * 64,
            filename="second.pem",
            sol_user="TESTSOL2",
            uploaded_at=now,
        )
    )
    db.commit()


def test_emit_persists_ticket_xml_and_zip_but_no_cdr(db, certificate, document_root, monkeypatch):
    _series(db, certificate["tenant_id"])
    calls = []

    def fake_emit(payload, **_):
        calls.append(payload)
        return emit_result()

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", fake_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-1",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.doc_status == "ISSUED"
    assert document.transport_status == "SENT"
    assert document.tax_status == "PENDING"
    assert document.ticket == "TICKET-SINTETICO-001"
    assert document.xml_path and document.zip_path
    assert document.cdr_path is None
    assert document.xml_hash == __import__("hashlib").sha256(b"<DespatchAdvice/>").hexdigest()
    assert document.zip_hash == __import__("hashlib").sha256(b"PK-SYNTHETIC-ZIP").hexdigest()
    assert document_root in __import__("pathlib").Path(document.xml_path).parents
    assert len(calls) == 1
    assert "client_secret" not in document.snapshot_json
    assert "sol_password" not in json.dumps(json.loads(document.response_json))


def test_reconcile_accepts_cdr_without_resending(db, certificate, document_root, monkeypatch):
    _series(db, certificate["tenant_id"])
    emitted = []

    def fake_emit(payload, **_):
        emitted.append(payload)
        return emit_result()

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", fake_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-2",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client,
        "despatch_status",
        lambda payload, **_: status_result("0", ["4093 - OBSERVACION SINTETICA"]),
    )

    reconciled = documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )

    assert reconciled.id == document.id
    assert reconciled.number == 1
    assert reconciled.transport_status == "DELIVERED"
    assert reconciled.tax_status == "ACCEPTED_WITH_OBSERVATIONS"
    assert reconciled.cdr_code == "0"
    assert reconciled.cdr_path
    assert len(emitted) == 1
    filename, mime, raw = documents.artifact(reconciled, "cdr")
    assert filename.startswith("R-20123456789-09-T001-1")
    assert mime == "application/zip"
    assert raw == b"PK-SYNTHETIC-CDR"


def test_pending_ticket_never_creates_or_resends(db, certificate, document_root, monkeypatch):
    _series(db, certificate["tenant_id"])
    emitted = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: (emitted.append(payload), emit_result())[1],
    )
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-3",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("98")
    )

    result = documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )

    assert result.transport_status == "SENT"
    assert result.tax_status == "PENDING"
    assert result.number == 1
    assert len(emitted) == 1
    assert len(documents.list_documents(db, tenant_id=certificate["tenant_id"])) == 1


def test_timeout_is_not_rejection_and_blocks_automatic_resend(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []

    def timeout(payload, **_):
        calls.append(payload)
        raise GreAdapterTimeout("sin respuesta", code="ADAPTER_TIMEOUT")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", timeout)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-timeout",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.transport_status == "TIMEOUT"
    assert document.tax_status == "PENDING"
    assert document.tax_status != "REJECTED"
    again = documents.emit_document(
        db,
        tenant_id=certificate["tenant_id"],
        document_id=document.id,
        preflight_client=ReadyClient(),
    )
    assert again.id == document.id
    assert again.transport_status == "TIMEOUT"
    assert len(calls) == 1


def test_unknown_status_requires_manual_review_without_resend(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    emitted = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: (emitted.append(payload), emit_result())[1],
    )
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-unknown",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("42")
    )
    result = documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )
    assert result.transport_status == "RECONCILING"
    assert result.tax_status == "UNKNOWN"
    assert len(emitted) == 1


def test_tenants_cannot_read_emit_or_download_other_tenant_documents(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    monkeypatch.setattr(
        documents.adapter_client, "emit_despatch", lambda payload, **_: emit_result()
    )
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="tenant-a",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )

    other_tenant = str(uuid.uuid4())
    db.execute(
        __import__("sqlalchemy").text("INSERT INTO tenants (id, slug) VALUES (:id, :slug)"),
        {"id": other_tenant, "slug": "other-" + other_tenant[:8]},
    )
    db.commit()
    _second_certificate(db, other_tenant)

    assert documents.get_document(db, tenant_id=other_tenant, document_id=document.id) is None
    with pytest.raises(GreNotFound):
        documents.emit_document(
            db,
            tenant_id=other_tenant,
            document_id=document.id,
            preflight_client=ReadyClient(),
        )
    with pytest.raises(GreNotFound):
        documents.reconcile_document(db, tenant_id=other_tenant, document_id=document.id)
    assert documents.artifact(document, "xml") is not None
    assert documents.get_document(db, tenant_id=other_tenant, document_id=document.id) is None


def _series_t005(db, tenant_id):
    series.create_series(
        db,
        tenant_id=tenant_id,
        environment_value="BETA",
        document_type="09",
        series="T005",
    )


def test_explicit_correlative_is_honoured_and_advances_the_series(
    db, certificate, document_root, monkeypatch
):
    _series_t005(db, certificate["tenant_id"])
    monkeypatch.setattr(
        documents.adapter_client, "emit_despatch", lambda payload, **_: emit_result()
    )

    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="explicit-number",
        request=despatch_request(series="T005"),
        number=88,
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.number == 88
    snapshot = json.loads(document.snapshot_json)
    assert snapshot["series"] == "T005" and snapshot["number"] == 88
    series_row = db.query(GreSeries).filter_by(series="T005").one()
    assert series_row.next_number >= 89


def test_explicit_correlative_cannot_be_reused_by_another_identity(
    db, certificate, document_root, monkeypatch
):
    _series_t005(db, certificate["tenant_id"])
    monkeypatch.setattr(
        documents.adapter_client, "emit_despatch", lambda payload, **_: emit_result()
    )
    documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="explicit-first",
        request=despatch_request(series="T005"),
        number=88,
        emit=True,
        preflight_client=ReadyClient(),
    )

    with pytest.raises(GreConflict) as error:
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="explicit-second",
            request=despatch_request(series="T005"),
            number=88,
            emit=True,
            preflight_client=ReadyClient(),
        )
    assert error.value.code == "NUMBER_ALREADY_USED"


def test_emit_refuses_to_resend_an_already_delivered_document(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    emitted = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: (emitted.append(payload), emit_result())[1],
    )
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="delivered",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("0")
    )
    documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )
    result = documents.emit_document(
        db,
        tenant_id=certificate["tenant_id"],
        document_id=document.id,
        preflight_client=ReadyClient(),
    )
    assert result.tax_status == "ACCEPTED"
    assert len(emitted) == 1


def test_ambiguous_emit_is_not_resent_and_stays_in_reconciliation(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    emitted = []

    def ambiguous(payload, **_):
        emitted.append(payload)
        result = emit_result()
        result.update(
            {
                "success": False,
                "transport_status": "RECONCILING",
                "tax_status": "UNKNOWN",
                "ticket": None,
                "ambiguous": True,
                "code": "SUNAT_SERVER_ERROR",
            }
        )
        return result

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", ambiguous)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="emit-ambiguous",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )

    assert document.transport_status == "RECONCILING"
    assert document.tax_status == "UNKNOWN"
    assert json.loads(document.response_json)["ambiguous"] is True
    assert document.xml_path and document.zip_path

    again = documents.emit_document(
        db,
        tenant_id=certificate["tenant_id"],
        document_id=document.id,
        preflight_client=ReadyClient(),
    )
    assert again.id == document.id
    assert again.transport_status == "RECONCILING"
    assert again.tax_status == "UNKNOWN"
    assert len(emitted) == 1


def test_resend_rejected_delivered_replaces_ticket_and_cdr(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []

    def first_emit(payload, **_):
        calls.append(payload)
        return emit_result("TICKET-1")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", first_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-rejected",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("99")
    )
    rejected = documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )
    assert rejected.tax_status == "REJECTED"
    assert rejected.transport_status == "DELIVERED"
    assert rejected.cdr_code == "99"

    def second_emit(payload, **_):
        calls.append(payload)
        return emit_result("TICKET-2")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", second_emit)
    resent = documents.resend_document(
        db,
        tenant_id=certificate["tenant_id"],
        document_id=document.id,
        preflight_client=ReadyClient(),
    )

    assert resent.id == rejected.id
    assert resent.number == 1
    assert resent.series == rejected.series
    assert resent.attempt_count == 2
    assert resent.ticket == "TICKET-2"
    assert resent.cdr_code is None
    assert resent.cdr_description is None
    assert resent.cdr_observations_json is None
    assert resent.transport_status == "SENT"
    assert resent.tax_status == "PENDING"
    assert len(calls) == 2


def test_resend_transport_error_is_allowed_and_increments_attempts(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []

    def failing_emit(payload, **_):
        calls.append(payload)
        raise RuntimeError("transporte caído")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", failing_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-transport",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    assert document.transport_status == "TRANSPORT_ERROR"
    assert document.attempt_count == 1

    def successful_emit(payload, **_):
        calls.append(payload)
        return emit_result("TICKET-3")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", successful_emit)
    resent = documents.resend_document(
        db,
        tenant_id=certificate["tenant_id"],
        document_id=document.id,
        preflight_client=ReadyClient(),
    )

    assert resent.id == document.id
    assert resent.attempt_count == 2
    assert resent.ticket == "TICKET-3"
    assert resent.transport_status == "SENT"
    assert resent.tax_status == "PENDING"
    assert len(calls) == 2


def test_resend_is_blocked_for_accepted_documents(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []
    monkeypatch.setattr(
        documents.adapter_client,
        "emit_despatch",
        lambda payload, **_: (calls.append(payload), emit_result())[1],
    )
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-accepted",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("0")
    )
    documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=document.id
    )

    with pytest.raises(GreConflict) as error:
        documents.resend_document(
            db,
            tenant_id=certificate["tenant_id"],
            document_id=document.id,
            preflight_client=ReadyClient(),
        )
    assert error.value.code == "DOCUMENT_NOT_RESENDABLE"
    assert len(calls) == 1


def test_resend_is_blocked_for_pending_and_unknown_states(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    monkeypatch.setattr(
        documents.adapter_client, "emit_despatch", lambda payload, **_: emit_result()
    )
    draft = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-pending",
        request=despatch_request(),
        preflight_client=ReadyClient(),
    )

    with pytest.raises(GreConflict) as pending_error:
        documents.resend_document(
            db,
            tenant_id=certificate["tenant_id"],
            document_id=draft.id,
            preflight_client=ReadyClient(),
        )
    assert pending_error.value.code == "DOCUMENT_NOT_RESENDABLE"

    uncertain = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-unknown",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    monkeypatch.setattr(
        documents.adapter_client, "despatch_status", lambda payload, **_: status_result("42")
    )
    documents.reconcile_document(
        db, tenant_id=certificate["tenant_id"], document_id=uncertain.id
    )
    with pytest.raises(GreConflict) as unknown_error:
        documents.resend_document(
            db,
            tenant_id=certificate["tenant_id"],
            document_id=uncertain.id,
            preflight_client=ReadyClient(),
        )
    assert unknown_error.value.code == "DOCUMENT_NOT_RESENDABLE"


def test_resend_never_sends_in_production(
    db, certificate, document_root, monkeypatch
):
    _series(db, certificate["tenant_id"])
    calls = []

    def failing_emit(payload, **_):
        calls.append(payload)
        raise RuntimeError("transporte caído")

    monkeypatch.setattr(documents.adapter_client, "emit_despatch", failing_emit)
    document = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="resend-production",
        request=despatch_request(),
        emit=True,
        preflight_client=ReadyClient(),
    )
    assert document.transport_status == "TRANSPORT_ERROR"
    document.environment = "PRODUCTION"

    with pytest.raises(GreNotReady) as error:
        documents.resend_document(
            db,
            tenant_id=certificate["tenant_id"],
            document_id=document.id,
            preflight_client=ReadyClient(),
        )
    assert error.value.code == "GRE_PRODUCTION_NOT_READY"
    assert len(calls) == 1
