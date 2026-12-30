from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def _role_permission_names(connection, role_id: str) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            text(
                "SELECT p.name FROM permissions p "
                "JOIN role_permissions rp ON rp.permission_id = p.id "
                "WHERE rp.role_id = :role_id"
            ),
            {"role_id": role_id},
        )
    }


def test_tenant_domains_migration_is_reversible(tmp_path: Path, monkeypatch) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'migration.db'}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    monkeypatch.setenv("SYSTUTOR_DATABASE_URL", url)
    command.stamp(config, "20260715_0010")
    command.upgrade(config, "20261202_0011")
    columns = {column["name"] for column in inspect(engine).get_columns("tenants")}
    assert {"domain", "site_suffix"}.issubset(columns)
    assert {"uq_tenants_domain", "uq_tenants_site_suffix"}.issubset(
        {i["name"] for i in inspect(engine).get_indexes("tenants")}
    )
    command.downgrade(config, "20260715_0010")
    assert "domain" not in {c["name"] for c in inspect(engine).get_columns("tenants")}
    command.upgrade(config, "20261202_0011")
    assert "site_suffix" in {c["name"] for c in inspect(engine).get_columns("tenants")}


def test_tenant_admin_permissions_migration_updates_existing_tenants(
    tmp_path: Path, monkeypatch
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'tenant_permissions.db'}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE permissions ("
                "id VARCHAR(36) PRIMARY KEY, name VARCHAR(150) NOT NULL, "
                "description TEXT, created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE roles ("
                "id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL, "
                "name VARCHAR(100) NOT NULL, description TEXT, is_active BOOLEAN NOT NULL, "
                "created_at DATETIME, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE role_permissions ("
                "id VARCHAR(36) PRIMARY KEY, role_id VARCHAR(36) NOT NULL, "
                "permission_id VARCHAR(36) NOT NULL, created_at DATETIME)"
            )
        )
        names = [
            "core.auth.me",
            "core.plugin.runtime.read",
            "core.platform.admin",
            "core.users.read",
            "core.roles.read",
            "core.plugin.read",
            "core.plugin.manage",
            "core.branches.read",
            "configuracion.company.manage",
            "ventas.order.create",
            "nubefact_compat.credentials.manage",
        ]
        for index, name in enumerate(names):
            connection.execute(
                text(
                    "INSERT INTO permissions (id, name) VALUES (:id, :name)"
                ),
                {"id": f"p{index}", "name": name},
            )
        connection.execute(
            text(
                "INSERT INTO roles (id, tenant_id, name, is_active) VALUES "
                "('tenant-admin', 'tenant-a', 'tenant_admin', 1), "
                "('custom-role', 'tenant-a', 'custom', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions (id, role_id, permission_id) VALUES "
                "('rp1', 'tenant-admin', 'p0'), "
                "('rp2', 'tenant-admin', 'p1'), "
                "('rp3', 'tenant-admin', 'p8'), "
                "('rp4', 'custom-role', 'p2')"
            )
        )

    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    monkeypatch.setenv("SYSTUTOR_DATABASE_URL", url)
    command.stamp(config, "20261202_0011")
    command.upgrade(config, "20261230_0012")

    with engine.begin() as connection:
        assigned = _role_permission_names(connection, "tenant-admin")
        assert assigned == {
            "core.auth.me",
            "core.plugin.runtime.read",
            "core.branches.read",
            "configuracion.company.manage",
            "ventas.order.create",
            "nubefact_compat.credentials.manage",
        }
        assert _role_permission_names(connection, "custom-role") == {"core.platform.admin"}

    command.downgrade(config, "20261202_0011")
    with engine.begin() as connection:
        assert _role_permission_names(connection, "tenant-admin") == {
            "core.auth.me",
            "core.plugin.runtime.read",
            "configuracion.company.manage",
            "ventas.order.create",
        }
        assert _role_permission_names(connection, "custom-role") == {"core.platform.admin"}

    command.upgrade(config, "20261230_0012")
    with engine.begin() as connection:
        assert "nubefact_compat.credentials.manage" in _role_permission_names(
            connection, "tenant-admin"
        )
