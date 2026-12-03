from __future__ import annotations

import importlib.util
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import systutor.kernel.models  # noqa: F401 - registers tenants before fiscal FK models
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

MIGRATION_PATH = Path(__file__).resolve().parents[1] / "migrations" / "0001_create_gre_tables.py"
FISCAL_QUEUE_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2] / "fiscal_queue" / "migrations" / "0001_create_fiscal_jobs.py"
)


def database_url() -> str:
    return os.environ.get(
        "SYSTUTOR_DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/librefact",
    )


def _load_migration(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"No se pudo cargar la migración {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_migration():
    return _load_migration(MIGRATION_PATH, "gre_migration_0001")


def load_fiscal_queue_migration():
    return _load_migration(FISCAL_QUEUE_MIGRATION_PATH, "fiscal_queue_migration_0001")


@pytest.fixture()
def db_engine():
    schema = "gre_test_" + uuid.uuid4().hex[:10]
    admin = create_engine(database_url(), future=True)
    with admin.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    engine = create_engine(
        database_url(),
        future=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))"
        )
        ConfigSunatCertificate.__table__.create(connection)
    with Session(engine) as session:
        load_migration().upgrade(session)
        load_fiscal_queue_migration().upgrade(session)
        session.commit()

    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


@pytest.fixture()
def db(db_engine) -> Session:
    factory = sessionmaker(bind=db_engine, class_=Session, autoflush=False, expire_on_commit=False)
    session = factory()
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
def certificate(db: Session, tenant_id: str) -> dict:
    from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate

    now = datetime.now(UTC)
    record = ConfigSunatCertificate(
        tenant_id=tenant_id,
        ruc="20123456789",
        subject="CN=LIBREFACT GRE TEST",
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


class NotReadyClient:
    def preflight(self, ruc: str, environment: str, **kwargs) -> dict:
        return {"status": "NOT_READY", "code": "GRE_CREDENTIALS_NOT_FOUND"}
