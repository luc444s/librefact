from __future__ import annotations

import importlib.util
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "0020_fiscal_artifact_archives.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0020", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _pg_bin() -> Path:
    for candidate in (
        Path("/usr/lib/postgresql/16/bin"),
        Path("/usr/lib/postgresql/15/bin"),
        Path("/usr/lib/postgresql/14/bin"),
    ):
        if (candidate / "initdb").is_file() and (candidate / "pg_ctl").is_file():
            return candidate
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    pytest.skip("PostgreSQL initdb/pg_ctl not available for migration test")
    raise AssertionError("unreachable")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def postgres_engine(tmp_path):
    bin_dir = _pg_bin()
    data_dir = tmp_path / "pgdata"
    socket_dir = tmp_path / "pgsocket"
    log_file = tmp_path / "postgres.log"
    socket_dir.mkdir()
    port = _free_port()
    subprocess.run(
        [
            str(bin_dir / "initdb"),
            "-D",
            str(data_dir),
            "-A",
            "trust",
            "-U",
            "postgres",
            "--no-sync",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            str(bin_dir / "pg_ctl"),
            "-D",
            str(data_dir),
            "-l",
            str(log_file),
            "-o",
            f"-p {port} -k {socket_dir} -h 127.0.0.1",
            "-w",
            "start",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    engine: Engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/postgres"
    )
    try:
        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)")
            )
            connection.execute(
                text(
                    "CREATE TABLE fiscal_emissions ("
                    "id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL)"
                )
            )
            connection.execute(
                text("INSERT INTO tenants (id) VALUES ('tenant-1')")
            )
            connection.execute(
                text(
                    "INSERT INTO fiscal_emissions (id, tenant_id) "
                    "VALUES ('emission-1', 'tenant-1')"
                )
            )
        yield engine
    finally:
        engine.dispose()
        subprocess.run(
            [str(bin_dir / "pg_ctl"), "-D", str(data_dir), "-m", "fast", "-w", "stop"],
            check=False,
            capture_output=True,
            text=True,
        )


def _columns(engine: Engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _insert_archive(session: Session, *, status: str = "PENDING") -> None:
    session.execute(
        text(
            """
            INSERT INTO fiscal_artifact_archives (
                id, tenant_id, entity_type, entity_id, environment, issuer_ruc,
                document_type, series, number, artifact_kind, source_path,
                source_hash, source_size, status
            ) VALUES (
                'archive-1', 'tenant-1', 'FISCAL_EMISSION', 'emission-1', 'BETA',
                '20608856197', '01', 'F001', 123, 'PDF',
                'storage/sunat/pdf/a.pdf', :hash, 10, :status
            )
            """
        ),
        {"hash": "a" * 64, "status": status},
    )


def test_migration_upgrade_downgrade_and_reupgrade_roundtrip(postgres_engine):
    migration = _load_migration()
    session_factory = sessionmaker(bind=postgres_engine)

    with session_factory() as session:
        migration.upgrade(session)
        session.commit()

    assert "fiscal_artifact_archives" in inspect(postgres_engine).get_table_names()
    assert {"pdf_path", "pdf_hash"} <= _columns(postgres_engine, "fiscal_emissions")
    archive_columns = _columns(postgres_engine, "fiscal_artifact_archives")
    for expected in (
        "id",
        "tenant_id",
        "entity_type",
        "entity_id",
        "environment",
        "issuer_ruc",
        "document_type",
        "series",
        "number",
        "artifact_kind",
        "source_path",
        "source_hash",
        "source_size",
        "status",
        "attempt_count",
        "max_attempts",
        "available_at",
        "locked_by",
        "locked_until",
        "bucket",
        "object_key",
        "etag",
        "archived_size",
        "archived_at",
        "last_error_code",
        "last_error_message",
        "created_at",
        "updated_at",
    ):
        assert expected in archive_columns

    with session_factory() as session:
        _insert_archive(session, status="PENDING")
        session.commit()

    with session_factory() as session:
        with pytest.raises(RuntimeError):
            migration.downgrade(session)
        session.rollback()

    # Table and columns are untouched after the refused downgrade.
    assert "fiscal_artifact_archives" in inspect(postgres_engine).get_table_names()
    assert {"pdf_path", "pdf_hash"} <= _columns(postgres_engine, "fiscal_emissions")

    with session_factory() as session:
        session.execute(
            text(
                "UPDATE fiscal_artifact_archives SET status = 'CANCELLED' "
                "WHERE id = 'archive-1'"
            )
        )
        session.commit()

    with session_factory() as session:
        migration.downgrade(session)
        session.commit()

    assert "fiscal_artifact_archives" not in inspect(postgres_engine).get_table_names()
    assert not ({"pdf_path", "pdf_hash"} & _columns(postgres_engine, "fiscal_emissions"))

    with session_factory() as session:
        migration.upgrade(session)
        session.commit()

    assert "fiscal_artifact_archives" in inspect(postgres_engine).get_table_names()
    assert {"pdf_path", "pdf_hash"} <= _columns(postgres_engine, "fiscal_emissions")


def test_migration_constraints_reject_invalid_archive_rows(postgres_engine):
    migration = _load_migration()
    session_factory = sessionmaker(bind=postgres_engine)
    with session_factory() as session:
        migration.upgrade(session)
        session.commit()

    with session_factory() as session:
        with pytest.raises(DBAPIError):
            _insert_archive(session, status="INVALID")
        session.rollback()

    with session_factory() as session:
        with pytest.raises(DBAPIError):
            session.execute(
                text(
                    """
                    INSERT INTO fiscal_artifact_archives (
                        id, tenant_id, entity_type, entity_id, environment,
                        issuer_ruc, document_type, series, number, artifact_kind,
                        source_path, source_hash, source_size
                    ) VALUES (
                        'archive-2', 'tenant-1', 'FISCAL_EMISSION', 'emission-1',
                        'BETA', '123', '01', 'F001', 123, 'PDF',
                        'storage/sunat/pdf/a.pdf', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 10
                    )
                    """
                )
            )
            session.commit()
        session.rollback()

    with session_factory() as session:
        migration.downgrade(session)
        session.commit()


MIGRATION_0021_PATH = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "0021_opaque_public_artifact_tokens.py"
)


def _load_migration_0021():
    spec = importlib.util.spec_from_file_location(
        "migration_0021", MIGRATION_0021_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_0021_adds_opaque_tokens_and_requeues_legacy_archived_rows(postgres_engine):
    migration_0020 = _load_migration()
    migration_0021 = _load_migration_0021()
    session_factory = sessionmaker(bind=postgres_engine)

    with session_factory() as session:
        migration_0020.upgrade(session)
        session.commit()

    with session_factory() as session:
        _insert_archive(session, status="ARCHIVED")
        session.execute(
            text(
                "UPDATE fiscal_artifact_archives "
                "SET object_key = 'tutofact/body-plus/PRODUCTION/a.xml' "
                "WHERE id = 'archive-1'"
            )
        )
        session.commit()

    with session_factory() as session:
        migration_0021.upgrade(session)
        session.commit()

    with session_factory() as session:
        row = session.execute(
            text(
                "SELECT public_token, status, object_key "
                "FROM fiscal_artifact_archives WHERE id = 'archive-1'"
            )
        ).one()
    token, status, object_key = row
    assert len(token) == 32
    assert all(ch in "0123456789abcdef" for ch in token)
    assert status == "PENDING"
    assert object_key is None

    with session_factory() as session:
        with pytest.raises(DBAPIError):
            session.execute(
                text(
                    "INSERT INTO fiscal_artifact_archives ("
                    "id, public_token, tenant_id, entity_type, entity_id, "
                    "environment, issuer_ruc, document_type, series, number, "
                    "artifact_kind, source_path, source_hash, source_size"
                    ") VALUES ("
                    "'archive-2', :token, 'tenant-1', 'FISCAL_EMISSION', "
                    "'emission-1', 'BETA', '20608856197', '01', 'F001', 124, "
                    "'PDF', 'storage/sunat/pdf/b.pdf', :hash, 10"
                    ")"
                ),
                {"token": token, "hash": "b" * 64},
            )
            session.commit()
        session.rollback()

    with session_factory() as session:
        migration_0021.downgrade(session)
        session.commit()
    assert "public_token" not in _columns(postgres_engine, "fiscal_artifact_archives")

    with session_factory() as session:
        migration_0021.upgrade(session)
        session.commit()
    assert "public_token" in _columns(postgres_engine, "fiscal_artifact_archives")
