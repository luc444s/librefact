from __future__ import annotations

import pytest

from plugins.gre.backend.errors import GreConflict, GreNotReady, GrePreflightNotReady
from plugins.gre.backend.models import GreSeries
from plugins.gre.backend.services import documents, series
from plugins.gre.tests.conftest import NotReadyClient, ReadyClient
from plugins.gre.tests.helpers import despatch_request


def _series(db, tenant_id, *, environment="BETA", document_type="09", value="T001"):
    return series.create_series(
        db,
        tenant_id=tenant_id,
        environment_value=environment,
        document_type=document_type,
        series=value,
    )


def test_series_are_isolated_by_tenant_ruc_environment_and_type(db, certificate):
    _series(db, certificate["tenant_id"])
    _series(db, certificate["tenant_id"], environment="PRODUCTION")
    _series(db, certificate["tenant_id"], document_type="31", value="V001")

    rows = series.list_series(db, tenant_id=certificate["tenant_id"])
    assert {(row.environment, row.document_type, row.series) for row in rows} == {
        ("BETA", "09", "T001"),
        ("PRODUCTION", "09", "T001"),
        ("BETA", "31", "V001"),
    }


def test_series_never_rewinds_a_reserved_correlative(db, certificate):
    record = _series(db, certificate["tenant_id"])
    record.next_number = 5
    db.flush()

    updated = _series(db, certificate["tenant_id"])
    assert updated.next_number == 5
    with pytest.raises(GreConflict):
        series.create_series(
            db,
            tenant_id=certificate["tenant_id"],
            environment_value="BETA",
            document_type="09",
            series="T001",
            next_number=2,
        )


def test_type31_requires_complete_transportista_payload(db, certificate):
    _series(db, certificate["tenant_id"], document_type="31", value="V001")
    with pytest.raises(ValueError):
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="synthetic-31-incomplete",
            request=despatch_request(document_type="31", series="V001"),
            emit=True,
            preflight_client=ReadyClient(),
        )

    row = db.query(GreSeries).filter_by(series="V001").one()
    assert row.next_number == 1
    assert documents.list_documents(db, tenant_id=certificate["tenant_id"]) == []


def test_not_ready_preflight_creates_nothing_and_reserves_nothing(db, certificate):
    _series(db, certificate["tenant_id"])
    with pytest.raises(GrePreflightNotReady) as error:
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="synthetic-not-ready",
            request=despatch_request(),
            emit=True,
            preflight_client=NotReadyClient(),
        )
    assert error.value.code == "GRE_CREDENTIALS_NOT_FOUND"

    assert documents.list_documents(db, tenant_id=certificate["tenant_id"]) == []
    assert db.query(GreSeries).filter_by(series="T001").one().next_number == 1


def test_production_emission_is_blocked_but_beta_is_allowed(db, certificate):
    _series(db, certificate["tenant_id"], environment="PRODUCTION")
    with pytest.raises(GreNotReady) as error:
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="synthetic-production",
            request=despatch_request(environment="PRODUCTION"),
            emit=True,
            preflight_client=ReadyClient(),
        )
    assert error.value.code == "GRE_PRODUCTION_NOT_READY"
    assert db.query(GreSeries).filter_by(environment="PRODUCTION").one().next_number == 1
