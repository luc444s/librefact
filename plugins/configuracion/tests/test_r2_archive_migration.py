from __future__ import annotations

import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "0011_r2_archive_permissions.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "configuracion_migration_0011", MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_schema(session: Session) -> None:
    session.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, is_active BOOLEAN)"))
    session.execute(
        text(
            "CREATE TABLE roles ("
            "id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36), name VARCHAR(100), "
            "is_active BOOLEAN)"
        )
    )
    session.execute(
        text(
            "CREATE TABLE permissions ("
            "id VARCHAR(36) PRIMARY KEY, name VARCHAR(150) UNIQUE)"
        )
    )
    session.execute(
        text(
            "CREATE TABLE role_permissions ("
            "id VARCHAR(36) PRIMARY KEY, role_id VARCHAR(36), permission_id VARCHAR(36), "
            "created_at TIMESTAMP)"
        )
    )
    session.execute(text("INSERT INTO tenants VALUES ('tenant-a', 1), ('tenant-b', 0)"))
    session.execute(
        text(
            "INSERT INTO roles VALUES "
            "('role-a', 'tenant-a', 'tenant_admin', 1), "
            "('role-b', 'tenant-b', 'tenant_admin', 0), "
            "('role-c', 'tenant-a', 'seller', 1)"
        )
    )
    session.execute(
        text(
            "INSERT INTO permissions VALUES "
            "('perm-read', 'configuracion.r2_archive.read'), "
            "('perm-manage', 'configuracion.r2_archive.manage'), "
            "('perm-other', 'configuracion.document_series.read')"
        )
    )
    session.execute(
        text(
            "INSERT INTO role_permissions VALUES "
            "('rp-1', 'role-a', 'perm-other', CURRENT_TIMESTAMP), "
            "('rp-2', 'role-c', 'perm-read', CURRENT_TIMESTAMP)"
        )
    )
    session.commit()


def _grants(session: Session) -> set[tuple[str, str]]:
    rows = session.execute(text("SELECT role_id, permission_id FROM role_permissions")).all()
    return {(row[0], row[1]) for row in rows}


def test_upgrade_grants_to_all_existing_tenant_admin_roles_idempotently():
    migration = _load_migration()
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        _create_schema(session)

        migration.upgrade(session)
        session.commit()
        first = _grants(session)
        assert {
            ("role-a", "perm-read"),
            ("role-a", "perm-manage"),
            ("role-b", "perm-read"),
            ("role-b", "perm-manage"),
        } <= first
        assert ("role-c", "perm-manage") not in first
        assert ("role-c", "perm-read") in first
        assert ("role-a", "perm-other") in first
        total = len(first)

        migration.upgrade(session)
        session.commit()
        assert len(_grants(session)) == total


def test_downgrade_removes_only_new_tenant_admin_grants():
    migration = _load_migration()
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        _create_schema(session)
        migration.upgrade(session)
        session.commit()

        migration.downgrade(session)
        session.commit()
        grants = _grants(session)
        assert ("role-a", "perm-read") not in grants
        assert ("role-a", "perm-manage") not in grants
        assert ("role-b", "perm-read") not in grants
        assert ("role-b", "perm-manage") not in grants
        assert ("role-a", "perm-other") in grants
        assert ("role-c", "perm-read") in grants

        migration.downgrade(session)
        session.commit()
        assert _grants(session) == {("role-a", "perm-other"), ("role-c", "perm-read")}


def test_upgrade_works_when_permissions_are_already_synced_and_without_created_at():
    migration = _load_migration()
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        session.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
        session.execute(
            text("CREATE TABLE roles (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36), name VARCHAR(100))")
        )
        session.execute(
            text("CREATE TABLE permissions (id VARCHAR(36) PRIMARY KEY, name VARCHAR(150))")
        )
        session.execute(
            text(
                "CREATE TABLE role_permissions ("
                "id VARCHAR(36) PRIMARY KEY, role_id VARCHAR(36), permission_id VARCHAR(36))"
            )
        )
        session.execute(text("INSERT INTO tenants VALUES ('tenant-a')"))
        session.execute(
            text("INSERT INTO roles VALUES ('role-a', 'tenant-a', 'tenant_admin')")
        )
        session.execute(
            text(
                "INSERT INTO permissions VALUES "
                "('perm-read', 'configuracion.r2_archive.read'), "
                "('perm-manage', 'configuracion.r2_archive.manage')"
            )
        )
        session.commit()

        migration.upgrade(session)
        session.commit()
        assert _grants(session) == {
            ("role-a", "perm-read"),
            ("role-a", "perm-manage"),
        }
