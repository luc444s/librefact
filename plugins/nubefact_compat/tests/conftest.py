from __future__ import annotations

import importlib
import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker


def _url():
    return os.environ.get("SYSTUTOR_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/librefact")


@pytest.fixture()
def pg_factory():
    schema = "nubefact_test_" + uuid.uuid4().hex[:10]
    try:
        admin = create_engine(_url(), future=True)
        with admin.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    except Exception as exc:
        pytest.skip(f"PostgreSQL infrastructure unavailable: {type(exc).__name__}")
    engine = create_engine(_url(), future=True, connect_args={"options": f"-csearch_path={schema}"})
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))")
    factory = sessionmaker(engine, class_=Session, expire_on_commit=False)
    with factory() as db:
        importlib.import_module("plugins.nubefact_compat.migrations.0001_create_nubefact_compat").upgrade(db)
        db.commit()
    try:
        yield factory
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


@pytest.fixture()
def integrations(pg_factory):
    from plugins.nubefact_compat.backend.models import NubefactIntegration
    ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    with pg_factory() as db:
        for index, tenant_id in enumerate(ids):
            db.execute(text("INSERT INTO tenants(id, slug) VALUES (:id, :slug)"), {"id": tenant_id, "slug": f"tenant-{index}"})
        rows = [NubefactIntegration(tenant_id=value, issuer_ruc="20123456789", environment="BETA", rate_limit_per_minute=2) for value in ids]
        db.add_all(rows); db.commit()
        return rows
