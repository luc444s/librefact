from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import inspect, text

revision = "0011"
down_revision = "0010"

PERMISSIONS = (
    "configuracion.r2_archive.read",
    "configuracion.r2_archive.manage",
)


def _permission_ids(bind) -> list[str]:
    rows = bind.execute(
        text(
            "SELECT id FROM permissions WHERE name IN "
            "('configuracion.r2_archive.read', 'configuracion.r2_archive.manage')"
        )
    ).all()
    return [row[0] for row in rows]


def _tenant_admin_role_ids(bind) -> list[str]:
    rows = bind.execute(
        text("SELECT id FROM roles WHERE name = 'tenant_admin'")
    ).all()
    return [row[0] for row in rows]


def _role_permission_columns(bind) -> set[str]:
    try:
        return {column["name"] for column in inspect(bind).get_columns("role_permissions")}
    except Exception:  # noqa: BLE001 - table contract is checked by real schema
        return {"id", "role_id", "permission_id", "created_at"}


def upgrade(db) -> None:
    bind = db.connection()
    permission_ids = _permission_ids(bind)
    role_ids = _tenant_admin_role_ids(bind)
    if not permission_ids or not role_ids:
        return
    existing_rows = bind.execute(
        text("SELECT role_id, permission_id FROM role_permissions")
    ).all()
    existing = {(row[0], row[1]) for row in existing_rows}
    columns = _role_permission_columns(bind)
    now = datetime.now(UTC)
    for role_id in role_ids:
        for permission_id in permission_ids:
            if (role_id, permission_id) in existing:
                continue
            values: dict[str, object] = {
                "id": str(uuid4()),
                "role_id": role_id,
                "permission_id": permission_id,
            }
            if "created_at" in columns:
                values["created_at"] = now
            names = ", ".join(values)
            params = ", ".join(f":{name}" for name in values)
            bind.execute(
                text(f"INSERT INTO role_permissions ({names}) VALUES ({params})"),
                values,
            )
            existing.add((role_id, permission_id))


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            "DELETE FROM role_permissions WHERE role_id IN "
            "(SELECT id FROM roles WHERE name = 'tenant_admin') "
            "AND permission_id IN "
            "(SELECT id FROM permissions WHERE name IN "
            "('configuracion.r2_archive.read', 'configuracion.r2_archive.manage'))"
        )
    )
