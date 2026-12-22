from __future__ import annotations

import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "migrations" / "0010_fiscal_onboarding.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "configuracion_migration_0010", MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_legacy_schema(session: Session) -> None:
    session.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
    session.execute(
        text(
            """
            CREATE TABLE cfg_sunat_certificate (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                ruc VARCHAR(11) NOT NULL UNIQUE
            )
            """
        )
    )
    session.execute(text("INSERT INTO tenants (id) VALUES ('tenant-a')"))
    session.execute(
        text(
            "INSERT INTO cfg_sunat_certificate (id, tenant_id, ruc) "
            "VALUES ('cert-a', 'tenant-a', '20123456789')"
        )
    )
    session.commit()


def test_upgrade_and_downgrade_preserve_certificate_rows() -> None:
    migration = _load_migration()
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        _create_legacy_schema(session)

        migration.upgrade(session)
        session.commit()

        tables = set(inspect(engine).get_table_names())
        assert "cfg_fiscal_onboarding" in tables
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("cfg_fiscal_onboarding")
        }
        assert columns == {
            "id",
            "tenant_id",
            "ruc",
            "sol_user",
            "secondary_user",
            "status",
            "last_error_code",
            "last_error_message",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        }

        session.execute(
            text(
                "INSERT INTO cfg_fiscal_onboarding "
                "(id, tenant_id, ruc, sol_user, status) VALUES "
                "('ob-a', 'tenant-a', '20123456789', 'PRIMARY1', 'FAILED')"
            )
        )
        session.commit()

        migration.upgrade(session)
        session.commit()

        migration.downgrade(session)
        session.commit()

        tables_after = set(inspect(engine).get_table_names())
        assert "cfg_fiscal_onboarding" not in tables_after
        assert "cfg_sunat_certificate" in tables_after
        certificates = session.execute(
            text("SELECT id, tenant_id, ruc FROM cfg_sunat_certificate")
        ).all()
        assert [(row.id, row.tenant_id, row.ruc) for row in certificates] == [
            ("cert-a", "tenant-a", "20123456789")
        ]

        migration.downgrade(session)
        session.commit()
        assert "cfg_sunat_certificate" in set(inspect(engine).get_table_names())


def test_status_check_rejects_unknown_state() -> None:
    migration = _load_migration()
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        session.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
        session.execute(
            text(
                "CREATE TABLE cfg_sunat_certificate "
                "(id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36), ruc VARCHAR(11))"
            )
        )
        session.commit()
        migration.upgrade(session)
        session.commit()
        try:
            session.execute(
                text(
                    "INSERT INTO cfg_fiscal_onboarding "
                    "(id, tenant_id, ruc, sol_user, status) VALUES "
                    "('ob-bad', 'tenant-a', '20123456789', 'PRIMARY1', 'PENDING')"
                )
            )
            session.commit()
            raise AssertionError("status PENDING no debe persistirse")
        except Exception as exc:  # noqa: BLE001
            assert "CHECK" in str(exc) or "constraint" in str(exc).lower()
