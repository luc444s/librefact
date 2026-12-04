from __future__ import annotations

import os
from uuid import uuid4

from sqlalchemy import text

import systutor.kernel.models  # noqa: F401 - register core tables before plugin DDL

from app.main import app
from systutor.api.seed import seed_demo_data
from systutor.core.database import build_session_factory
from systutor.kernel.plugins.persistent import (
    enable_plugin,
    sync_plugin_registry_state,
    upgrade_plugin,
)

DEFAULT_PLUGINS = (
    "crm",
    "configuracion",
    "compras",
    "ventas",
    "stock",
    "gre",
    "fiscal_queue",
    "fiscal_annulments",
    "nubefact_compat",
)


def main() -> None:
    settings = app.state.settings
    registry = app.state.plugin_registry
    session_factory = build_session_factory(settings)

    with session_factory() as db:
        seeded = seed_demo_data(db, settings, app.state.plugin_runtime.list_results())
        print(
            "[backend] demo tenant/user ready: "
            f"{seeded['user_email']} (tenant={seeded['tenant_id']})",
            flush=True,
        )

    selected_plugins = tuple(
        plugin.strip()
        for plugin in os.getenv(
            "SYSTUTOR_ENABLED_PLUGINS", ",".join(DEFAULT_PLUGINS)
        ).split(",")
        if plugin.strip()
    )

    with session_factory() as session:
        sync_plugin_registry_state(session, registry=registry)
        known = {
            record.plugin_id
            for record in session.execute(text("SELECT plugin_id FROM plugin_registry")).all()
        }
        missing = [plugin_id for plugin_id in selected_plugins if plugin_id not in known]
        if missing:
            raise SystemExit(f"[backend] plugins not found: {', '.join(missing)}")

        granted_permissions: list[str] = []
        for plugin_id in selected_plugins:
            record = upgrade_plugin(session, registry=registry, plugin_id=plugin_id)
            if not record.is_enabled:
                record = enable_plugin(session, registry=registry, plugin_id=plugin_id)
            granted_permissions.extend(record.permissions_json)
            print(
                f"[backend] plugin {record.plugin_id}: "
                f"{record.state} migration={record.migration_version}",
                flush=True,
            )

        tenant = session.scalar(
            text("SELECT id FROM tenants WHERE slug = :slug"),
            {"slug": settings.seed_demo_tenant_slug},
        )
        if tenant is not None:
            admin_role = session.scalar(
                text(
                    "SELECT id FROM roles "
                    "WHERE tenant_id = :tenant_id AND name = 'admin'"
                ),
                {"tenant_id": tenant},
            )
            if admin_role is not None:
                for permission_name in sorted(set(granted_permissions)):
                    permission = session.scalar(
                        text("SELECT id FROM permissions WHERE name = :name"),
                        {"name": permission_name},
                    )
                    if permission is None:
                        continue
                    session.execute(
                        text(
                            """
                            INSERT INTO role_permissions (id, role_id, permission_id, created_at)
                            VALUES (:id, :role_id, :permission_id, NOW())
                            ON CONFLICT DO NOTHING
                            """
                        ),
                        {
                            "id": str(uuid4()),
                            "role_id": admin_role,
                            "permission_id": permission,
                        },
                    )
        session.commit()


if __name__ == "__main__":
    main()
