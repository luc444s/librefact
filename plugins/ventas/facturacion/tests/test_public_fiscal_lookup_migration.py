from __future__ import annotations

import importlib.util
import shutil
import socket
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "0022_public_fiscal_lookup.py"
)

EXPECTED_INDEXES = {
    "ix_fiscal_emissions_public_lookup",
    "ix_fiscal_artifact_archives_public_lookup",
    "ix_fiscal_credit_notes_public_lookup",
    "ix_fiscal_debit_notes_public_lookup",
}


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0022", MIGRATION_PATH)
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
                text(
                    "CREATE TABLE fiscal_emissions ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "tenant_id VARCHAR(36) NOT NULL, "
                    "document_type VARCHAR(20) NOT NULL, "
                    "document_series VARCHAR(4) NOT NULL, "
                    "document_number INTEGER NOT NULL, "
                    "status VARCHAR(20) NOT NULL, "
                    "environment VARCHAR(16), "
                    "request_payload TEXT)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE fiscal_artifact_archives ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "tenant_id VARCHAR(36) NOT NULL, "
                    "entity_type VARCHAR(24) NOT NULL, "
                    "entity_id VARCHAR(36) NOT NULL, "
                    "artifact_kind VARCHAR(4) NOT NULL, "
                    "status VARCHAR(16) NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE fiscal_credit_notes ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "issuer_ruc VARCHAR(11) NOT NULL, "
                    "series VARCHAR(4) NOT NULL, "
                    "number INTEGER NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE fiscal_debit_notes ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "issuer_ruc VARCHAR(11) NOT NULL, "
                    "series VARCHAR(4) NOT NULL, "
                    "number INTEGER NOT NULL)"
                )
            )
            rows = [
                (
                    "em-valid",
                    ('{"issuer": {"ruc": "20608856197"}, '
                     '"totals": {"total": 118.0}}'),
                ),
                (
                    "em-valid-string",
                    ('{"issuer": {"ruc": "20123456789"}, '
                     '"totals": {"total": "50.25"}}'),
                ),
                ("em-null", None),
                ("em-empty", ""),
                ("em-invalid-json", "{not json"),
                ("em-missing-fields", '{"issuer": {}, "totals": {}}'),
                (
                    "em-invalid-ruc",
                    '{"issuer": {"ruc": "123"}, "totals": {"total": 10}}',
                ),
                (
                    "em-invalid-total",
                    ('{"issuer": {"ruc": "20608856197"}, '
                     '"totals": {"total": "abc"}}'),
                ),
                (
                    "em-negative-total",
                    ('{"issuer": {"ruc": "20608856197"}, '
                     '"totals": {"total": -5}}'),
                ),
                ("em-array", "[1, 2, 3]"),
            ]
            for emission_id, payload in rows:
                connection.execute(
                    text(
                        "INSERT INTO fiscal_emissions ("
                        "id, tenant_id, document_type, document_series, "
                        "document_number, status, environment, request_payload"
                        ") VALUES ("
                        ":id, 'tenant-1', 'FACTURA', 'F001', 1, 'ACCEPTED', "
                        "'PRODUCTION', :payload)"
                    ),
                    {"id": emission_id, "payload": payload},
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


def _indexes(engine: Engine) -> set[str]:
    return {index["name"] for index in inspect(engine).get_indexes("fiscal_emissions")} | {
        index["name"] for index in inspect(engine).get_indexes("fiscal_artifact_archives")
    } | {
        index["name"] for index in inspect(engine).get_indexes("fiscal_credit_notes")
    } | {
        index["name"] for index in inspect(engine).get_indexes("fiscal_debit_notes")
    }


def _row(session: Session, emission_id: str) -> tuple[str | None, Decimal | None]:
    row = session.execute(
        text(
            "SELECT issuer_ruc, total_amount FROM fiscal_emissions WHERE id = :id"
        ),
        {"id": emission_id},
    ).one()
    return row[0], row[1]


def test_migration_upgrade_backfill_downgrade_and_reupgrade(postgres_engine):
    migration = _load_migration()
    session_factory = sessionmaker(bind=postgres_engine)

    with session_factory() as session:
        migration.upgrade(session)
        session.commit()

    assert {"issuer_ruc", "total_amount"} <= _columns(
        postgres_engine, "fiscal_emissions"
    )
    assert EXPECTED_INDEXES <= _indexes(postgres_engine)

    partial = postgres_engine.connect().execute(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE indexname = 'ix_fiscal_artifact_archives_public_lookup'"
        )
    ).scalar_one()
    assert "WHERE" in partial
    assert "ARCHIVED" in partial
    assert "artifact_kind" in partial

    with session_factory() as session:
        assert _row(session, "em-valid") == ("20608856197", Decimal("118.00"))
        assert _row(session, "em-valid-string") == ("20123456789", Decimal("50.25"))
        assert _row(session, "em-null") == (None, None)
        assert _row(session, "em-empty") == (None, None)
        assert _row(session, "em-invalid-json") == (None, None)
        assert _row(session, "em-missing-fields") == (None, None)
        assert _row(session, "em-invalid-ruc") == (None, Decimal("10.00"))
        assert _row(session, "em-invalid-total") == ("20608856197", None)
        assert _row(session, "em-negative-total") == ("20608856197", None)
        assert _row(session, "em-array") == (None, None)
        count = session.execute(
            text("SELECT count(*) FROM fiscal_emissions")
        ).scalar_one()
        assert count == 10

    with session_factory() as session:
        migration.downgrade(session)
        session.commit()

    assert not ({"issuer_ruc", "total_amount"} & _columns(
        postgres_engine, "fiscal_emissions"
    ))
    assert not (EXPECTED_INDEXES & _indexes(postgres_engine))
    with session_factory() as session:
        count = session.execute(
            text("SELECT count(*) FROM fiscal_emissions")
        ).scalar_one()
        assert count == 10

    with session_factory() as session:
        migration.upgrade(session)
        session.commit()

    assert {"issuer_ruc", "total_amount"} <= _columns(
        postgres_engine, "fiscal_emissions"
    )
    assert EXPECTED_INDEXES <= _indexes(postgres_engine)
    with session_factory() as session:
        assert _row(session, "em-valid") == ("20608856197", Decimal("118.00"))
        assert _row(session, "em-invalid-json") == (None, None)
