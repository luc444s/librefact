from __future__ import annotations

import importlib.util
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[3]
GRE_MIGRATION_PATH = ROOT / "plugins" / "gre" / "migrations" / "0001_create_gre_tables.py"
FISCAL_QUEUE_MIGRATION_PATH = (
    ROOT / "plugins" / "fiscal_queue" / "migrations" / "0001_create_fiscal_jobs.py"
)
FISCAL_QUEUE_MIGRATION_0002_PATH = (
    ROOT / "plugins" / "fiscal_queue" / "migrations" / "0002_general_documents_operations.py"
)


def database_url() -> str:
    return os.environ.get(
        "SYSTUTOR_DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/librefact",
    )


def load_migration(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"No se pudo cargar la migración {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def db_engine():
    schema = "fiscal_queue_test_" + uuid.uuid4().hex[:10]
    admin = create_engine(database_url(), future=True)
    with admin.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    engine = create_engine(
        database_url(),
        future=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
    from plugins.ventas.facturacion.backend.models import (
        FiscalCreditNote,
        FiscalDebitNote,
    )

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))"
        )
        ConfigSunatCertificate.__table__.create(connection)
        connection.exec_driver_sql(
            "CREATE TABLE fiscal_emissions (id VARCHAR(36) PRIMARY KEY)"
        )
        FiscalCreditNote.__table__.create(connection)
        FiscalDebitNote.__table__.create(connection)
    with Session(engine) as session:
        load_migration(
            GRE_MIGRATION_PATH, "gre_migration_0001_for_fiscal_queue"
        ).upgrade(session)
        load_migration(
            FISCAL_QUEUE_MIGRATION_PATH, "fiscal_queue_migration_0001"
        ).upgrade(session)
        load_migration(
            FISCAL_QUEUE_MIGRATION_0002_PATH, "fiscal_queue_migration_0002"
        ).upgrade(session)
        session.commit()

    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


@pytest.fixture()
def session_factory(db_engine):
    factory = sessionmaker(
        bind=db_engine, class_=Session, autoflush=False, expire_on_commit=False
    )
    yield factory


@pytest.fixture()
def db(session_factory) -> Session:
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def tenant_id(db: Session) -> str:
    value = str(uuid.uuid4())
    db.execute(
        text("INSERT INTO tenants (id, slug) VALUES (:id, :slug)"),
        {"id": value, "slug": "tenant-" + value[:8]},
    )
    db.commit()
    return value


@pytest.fixture()
def second_tenant_id(db: Session) -> str:
    value = str(uuid.uuid4())
    db.execute(
        text("INSERT INTO tenants (id, slug) VALUES (:id, :slug)"),
        {"id": value, "slug": "tenant-" + value[:8]},
    )
    db.commit()
    return value


@pytest.fixture()
def certificate(db: Session, tenant_id: str) -> dict:
    from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate

    now = datetime.now(UTC)
    record = ConfigSunatCertificate(
        tenant_id=tenant_id,
        ruc="20123456789",
        subject="CN=LIBREFACT FISCAL QUEUE TEST",
        issuer="CN=LIBREFACT TEST CA",
        serial="01",
        not_before=now - timedelta(days=1),
        not_after=now + timedelta(days=30),
        fingerprint_sha256="a" * 64,
        filename="synthetic.pem",
        sol_user="TESTSOL",
        uploaded_at=now,
    )
    db.add(record)
    db.commit()
    return {"tenant_id": tenant_id, "ruc": record.ruc}


class ReadyClient:
    def preflight(self, ruc: str, environment: str, **kwargs) -> dict:
        return {"status": "READY", "code": "READY"}
