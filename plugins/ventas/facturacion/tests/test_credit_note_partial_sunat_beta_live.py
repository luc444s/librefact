"""One representative live Catálogo 09 partial note against SUNAT beta.

Run only when LIBREFACT_REQUIRE_LIVE_SUNAT=1.  The deterministic idempotency key
guarantees this test can never emit a second note for the same invoice/amount.
It never retries an emitted document: an UNKNOWN note is reconciled by status
consultation only.
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.backend.models import FiscalEmission

DEFAULT_BETA_INVOICE_ID = "5c983e7f-2c39-40af-b5f0-f3626c36776d"  # F001-4
DEFAULT_TENANT_ID = "bb16e48f-c5bc-43bc-a6af-13b7f4084582"
DEFAULT_AMOUNT = "1.00"


def _session_factory():
    from systutor.core.config import Settings
    from systutor.core.database import build_session_factory

    url = os.environ.get(
        "SYSTUTOR_DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/librefact",
    )
    settings = Settings(database_url=url)
    return build_session_factory(settings)


@pytest.mark.skipif(
    os.environ.get("LIBREFACT_REQUIRE_LIVE_SUNAT") != "1",
    reason="Live SUNAT beta check requires LIBREFACT_REQUIRE_LIVE_SUNAT=1",
)
def test_partial_credit_note_reason_09_against_real_sunat_beta(capsys):
    assert os.environ.get("LIBREFACT_SUNAT_ENV", "beta").lower() == "beta"
    invoice_id = os.environ.get("LIBREFACT_LIVE_INVOICE_ID", DEFAULT_BETA_INVOICE_ID)
    series = os.environ.get("LIBREFACT_LIVE_CREDIT_NOTE_SERIES", "F001")
    tenant_id = os.environ.get("LIBREFACT_LIVE_TENANT_ID", DEFAULT_TENANT_ID)
    amount = os.environ.get("LIBREFACT_LIVE_PARTIAL_AMOUNT", DEFAULT_AMOUNT)
    key = os.environ.get(
        "LIBREFACT_LIVE_IDEMPOTENCY_KEY",
        f"catalog09-partial-{invoice_id}-09-{amount}",
    )
    request = {
        "affected_document_id": invoice_id,
        "series": series,
        "reason_code": "09",
        "reason": "DISMINUCION EN EL VALOR - PRUEBA BETA CATALOGO 09",
        "amount": amount,
    }

    factory = _session_factory()
    with factory() as session:
        from sqlalchemy import select

        emission = session.scalar(select(FiscalEmission).where(FiscalEmission.id == invoice_id))
        assert emission is not None, "Factura beta no encontrada"
        original_payload_hash = hashlib.sha256((emission.request_payload or "").encode()).hexdigest()
        original_fields = {
            "status": emission.status,
            "document_type": emission.document_type,
            "document_series": emission.document_series,
            "document_number": emission.document_number,
            "xml_signed_hash": emission.xml_signed_hash,
            "cdr_zip_hash": emission.cdr_zip_hash,
            "request_payload": emission.request_payload,
        }

        note = service.create(
            session,
            tenant_id=tenant_id,
            idempotency_key=key,
            request=request,
        )
        session.commit()

        if note.tax_status == "UNKNOWN":
            # Reconciliation is a status consultation; it never emits again.
            note = service.reconcile(session, tenant_id, note.id)
            session.commit()

        assert note.transport_status == "DELIVERED", note.response_json
        assert note.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"), note.response_json
        assert note.cdr_code == "0", note.response_json
        assert note.reason_code == "09"
        assert note.total is not None and note.total > 0
        assert note.xml_path and note.pdf_path and note.cdr_path
        assert note.source_snapshot_hash == original_payload_hash

        session.refresh(emission)
        assert original_fields == {
            "status": emission.status,
            "document_type": emission.document_type,
            "document_series": emission.document_series,
            "document_number": emission.document_number,
            "xml_signed_hash": emission.xml_signed_hash,
            "cdr_zip_hash": emission.cdr_zip_hash,
            "request_payload": emission.request_payload,
        }

        # Repeating the deterministic key returns the same note and never
        # reserves another correlativo.
        repeated = service.create(
            session,
            tenant_id=tenant_id,
            idempotency_key=key,
            request=request,
        )
        assert repeated.id == note.id

        evidence = {
            "note_id": note.id,
            "document": f"07 {note.series}-{note.number}",
            "affected": f"01 {note.affected_series}-{note.affected_number}",
            "reason_code": note.reason_code,
            "mechanism": note.mechanism,
            "total": str(note.total),
            "transport_status": note.transport_status,
            "tax_status": note.tax_status,
            "cdr_code": note.cdr_code,
            "xml_hash": note.xml_hash,
            "cdr_hash": note.cdr_hash,
            "original_snapshot_unchanged": True,
        }
        print("SUNAT_BETA_CATALOG09_EVIDENCE=" + json.dumps(evidence, sort_keys=True))
        captured = capsys.readouterr()
        assert "SUNAT_BETA_CATALOG09_EVIDENCE" in captured.out
