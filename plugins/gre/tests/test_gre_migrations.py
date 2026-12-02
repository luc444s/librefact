from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from plugins.gre.backend.services import documents, series
from plugins.gre.tests.conftest import ReadyClient, load_migration
from plugins.gre.tests.helpers import despatch_request


def test_downgrade_removes_new_tables_on_temporary_database(db_engine):
    migration = load_migration()
    with Session(db_engine) as session:
        assert {"gre_series", "gre_documents"} <= set(inspect(db_engine).get_table_names())
        migration.downgrade(session)
        session.commit()
        assert "gre_documents" not in inspect(db_engine).get_table_names()
        assert "gre_series" not in inspect(db_engine).get_table_names()


def test_downgrade_fails_closed_when_issued_guides_exist(db, certificate):
    series.create_series(
        db,
        tenant_id=certificate["tenant_id"],
        environment_value="BETA",
        document_type="09",
        series="T001",
    )
    documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="downgrade-guard",
        request=despatch_request(),
        preflight_client=ReadyClient(),
    )
    with pytest.raises(RuntimeError):
        load_migration().downgrade(db)

    assert db.execute(text("SELECT count(*) FROM gre_documents")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM gre_series")).scalar() == 1


def test_migration_declares_global_identity_and_idempotency_constraints(db):
    constraints = db.execute(
        text(
            """
            SELECT conname
            FROM pg_constraint
            WHERE conrelid IN ('gre_documents'::regclass, 'gre_series'::regclass)
            """
        )
    ).scalars()
    names = set(constraints)
    assert "uq_gre_document_identity" in names
    assert "uq_gre_document_idempotency" in names
    assert "uq_gre_series_identity" in names
