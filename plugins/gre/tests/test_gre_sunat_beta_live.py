"""Live GRE Remitente 09 submission against SUNAT beta.

Runs only with ``LIBREFACT_REQUIRE_LIVE_SUNAT=1``. The deterministic
Idempotency-Key guarantees this test can never emit a second guide for the same
tenant/series/recipient. An UNKNOWN guide is reconciled by ticket consultation
only; it is never re-sent.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date

import pytest

from plugins.gre.backend.services import documents, series

pytestmark = pytest.mark.skip(reason="SUNAT_BETA_VALIDATED=NOT_APPLICABLE: SUNAT no ofrece beta REST para GRE; usar Nubefact sandbox (GreNubefactSandboxTest).")


def _session_factory():
    from systutor.core.config import Settings
    from systutor.core.database import build_session_factory

    url = os.environ.get(
        "SYSTUTOR_DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/librefact",
    )
    return build_session_factory(Settings(database_url=url))


@pytest.mark.skipif(
    os.environ.get("LIBREFACT_REQUIRE_LIVE_SUNAT") != "1",
    reason="Live SUNAT beta check requires LIBREFACT_REQUIRE_LIVE_SUNAT=1",
)
def test_gre_remitente_09_against_real_sunat_beta(capsys):
    required = (
        "LIBREFACT_GRE_LIVE_TENANT_ID",
        "LIBREFACT_GRE_LIVE_SERIES",
        "LIBREFACT_GRE_LIVE_RECIPIENT_DOC_NUMBER",
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        pytest.fail("Live GRE prerequisites missing: " + ", ".join(missing))

    tenant_id = os.environ["LIBREFACT_GRE_LIVE_TENANT_ID"]
    series_value = os.environ["LIBREFACT_GRE_LIVE_SERIES"]
    recipient = os.environ["LIBREFACT_GRE_LIVE_RECIPIENT_DOC_NUMBER"]
    idempotency_key = os.environ.get(
        "LIBREFACT_GRE_LIVE_IDEMPOTENCY_KEY",
        f"gre-beta-{tenant_id}-{series_value}-{recipient}",
    )
    request = {
        "environment": "BETA",
        "document_type": "09",
        "series": series_value,
        "issue_date": date.today().isoformat(),
        "issuer_name": os.environ.get("LIBREFACT_GRE_LIVE_ISSUER_NAME", "EMISOR PRUEBA SAC"),
        "recipient": {
            "doc_type": os.environ.get("LIBREFACT_GRE_LIVE_RECIPIENT_DOC_TYPE", "6"),
            "doc_number": recipient,
            "name": os.environ.get("LIBREFACT_GRE_LIVE_RECIPIENT_NAME", "DESTINATARIO PRUEBA"),
        },
        "shipment": {
            "transfer_code": "01",
            "transfer_mode": "02",
            "transfer_date": date.today().isoformat(),
            "weight_total": 1.0,
            "weight_unit": "KGM",
            "departure": {"ubigeo": "150101", "address": "PARTIDA PRUEBA"},
            "arrival": {"ubigeo": "150122", "address": "LLEGADA PRUEBA"},
        },
        "items": [
            {"code": "P001", "description": "BIEN DE PRUEBA", "quantity": 1, "unit": "NIU"}
        ],
    }

    factory = _session_factory()
    with factory() as session:
        series.create_series(
            session,
            tenant_id=tenant_id,
            environment_value="BETA",
            document_type="09",
            series=series_value,
            next_number=(
                int(os.environ["LIBREFACT_GRE_LIVE_SERIES_START"])
                if os.environ.get("LIBREFACT_GRE_LIVE_SERIES_START")
                else None
            ),
        )
        session.commit()

        document = documents.create_document(
            session,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request=request,
            emit=True,
        )
        session.commit()
        assert document.ticket, document.response_json

        for _ in range(10):
            document = documents.reconcile_document(
                session, tenant_id=tenant_id, document_id=document.id
            )
            session.commit()
            if document.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
                break
            time.sleep(3)

        assert document.transport_status == "DELIVERED", document.response_json
        assert document.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"), document.response_json
        assert document.cdr_code == "0", document.response_json
        assert document.xml_hash and document.zip_hash and document.cdr_hash
        assert document.has_xml and document.has_zip and document.has_cdr

        repeated = documents.create_document(
            session,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request=request,
            emit=True,
        )
        assert repeated.id == document.id
        assert repeated.number == document.number

        evidence = {
            "document_id": document.id,
            "identity": f"09 {document.series}-{document.number}",
            "issuer_ruc": document.issuer_ruc,
            "environment": document.environment,
            "ticket": document.ticket,
            "doc_status": document.doc_status,
            "transport_status": document.transport_status,
            "tax_status": document.tax_status,
            "cdr_code": document.cdr_code,
            "xml_hash": document.xml_hash,
            "zip_hash": document.zip_hash,
            "cdr_hash": document.cdr_hash,
        }
        print("SUNAT_BETA_GRE_EVIDENCE=" + json.dumps(evidence, sort_keys=True))
        captured = capsys.readouterr()
        assert "SUNAT_BETA_GRE_EVIDENCE" in captured.out
