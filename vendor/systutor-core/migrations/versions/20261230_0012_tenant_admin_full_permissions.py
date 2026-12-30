"""grant tenant_admin every plugin permission and selected core permissions

Revision ID: 20261230_0012
Revises: 20261202_0011
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261230_0012"
down_revision = "20261202_0011"
branch_labels = None
depends_on = None

CORE_PERMISSIONS = {
    "core.auth.me",
    "core.plugin.runtime.read",
    "core.audit.read",
    "core.event.read",
    "core.branches.read",
    "core.branches.manage",
    "core.documents.read",
    "core.documents.manage",
    "core.signatures.read",
    "core.signatures.manage",
}
LEGACY_CORE_PERMISSIONS = {"core.auth.me", "core.plugin.runtime.read"}
LEGACY_PREFIXES = ("configuracion.", "ventas.", "gre.")


def _eligible(name: str, *, legacy: bool) -> bool:
    if legacy:
        return name in LEGACY_CORE_PERMISSIONS or name.startswith(LEGACY_PREFIXES)
    if name.startswith("core."):
        return name in CORE_PERMISSIONS
    return True


def _sync_tenant_admin_roles(*, legacy: bool) -> None:
    bind = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
    )
    roles = sa.table(
        "roles",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("id", sa.String),
        sa.column("role_id", sa.String),
        sa.column("permission_id", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )

    permission_ids = [
        row.id
        for row in bind.execute(sa.select(permissions.c.id, permissions.c.name))
        if _eligible(row.name, legacy=legacy)
    ]
    role_ids = [
        row.id
        for row in bind.execute(sa.select(roles.c.id).where(roles.c.name == "tenant_admin"))
    ]
    if not role_ids:
        return

    bind.execute(sa.delete(role_permissions).where(role_permissions.c.role_id.in_(role_ids)))
    now = datetime.now(UTC)
    rows = [
        {
            "id": str(uuid4()),
            "role_id": role_id,
            "permission_id": permission_id,
            "created_at": now,
        }
        for role_id in role_ids
        for permission_id in permission_ids
    ]
    if rows:
        bind.execute(role_permissions.insert(), rows)


def upgrade() -> None:
    _sync_tenant_admin_roles(legacy=False)


def downgrade() -> None:
    _sync_tenant_admin_roles(legacy=True)
