from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import systutor.kernel.models  # noqa: F401 - register core tables before plugin DDL
from app.main import app
from sqlalchemy import select, text, update
from systutor.api.seed import seed_demo_data
from systutor.core.database import build_session_factory
from systutor.kernel.plugins.persistent import (
    enable_plugin,
    sync_plugin_registry_state,
    upgrade_plugin,
)

from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.configuracion.backend.services import provision_tenant_defaults
from plugins.gre.backend.config import configured_environment
from plugins.gre.backend.models import GreSeries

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

DEFAULT_SEED_FILE = "/app/docker/app/seed.json"


def _load_series_seed() -> dict:
    path = Path(os.getenv("SYSTUTOR_SEED_SERIES_FILE", DEFAULT_SEED_FILE))
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _apply_document_series(
    db,
    *,
    tenant_id: str,
    created_by: str,
    items: list[dict],
) -> int:
    applied = 0

    for item in items:
        document_type = str(item["document_type"])
        series = str(item["series"])
        row = db.scalar(
            select(ConfigDocumentSeries).where(
                ConfigDocumentSeries.tenant_id == tenant_id,
                ConfigDocumentSeries.document_type == document_type,
                ConfigDocumentSeries.series == series,
                ConfigDocumentSeries.branch_id.is_(None),
            )
        )
        initial_number = int(item.get("initial_number", 1))
        next_number = int(item.get("next_number", initial_number))
        is_default = bool(item.get("is_default", False))
        is_active = bool(item.get("is_active", True))

        if row is None:
            row = ConfigDocumentSeries(
                tenant_id=tenant_id,
                branch_id=None,
                document_type=document_type,
                series=series,
                initial_number=initial_number,
                next_number=next_number,
                is_default=is_default,
                is_active=is_active,
                created_by=created_by,
            )
            db.add(row)
        else:
            row.initial_number = min(row.initial_number, initial_number)
            row.next_number = max(row.next_number, next_number)
            row.is_active = is_active or row.is_active
            if is_default:
                row.is_default = True

        if is_default:
            db.flush()
            db.execute(
                update(ConfigDocumentSeries)
                .where(
                    ConfigDocumentSeries.tenant_id == tenant_id,
                    ConfigDocumentSeries.document_type == document_type,
                    ConfigDocumentSeries.branch_id.is_(None),
                    ConfigDocumentSeries.id != row.id,
                )
                .values(is_default=False)
            )
        db.flush()
        applied += 1

    return applied


def _apply_gre_series(db, *, tenant_id: str, items: list[dict]) -> int:
    applied = 0
    default_ruc = os.getenv("LIBREFACT_SUNAT_RUC", "").strip()
    default_environment = configured_environment()

    for item in items:
        issuer_ruc = str(item.get("issuer_ruc") or default_ruc).strip()
        if not issuer_ruc:
            print("[backend] GRE series skipped: LIBREFACT_SUNAT_RUC is empty", flush=True)
            continue
        environment = str(item.get("environment") or default_environment).upper()
        document_type = str(item["document_type"]).zfill(2)
        series = str(item["series"])
        next_number = int(item.get("next_number", 1))
        enabled = bool(item.get("enabled", True))

        row = db.scalar(
            select(GreSeries).where(
                GreSeries.tenant_id == tenant_id,
                GreSeries.issuer_ruc == issuer_ruc,
                GreSeries.environment == environment,
                GreSeries.document_type == document_type,
                GreSeries.series == series,
            )
        )
        if row is None:
            db.add(
                GreSeries(
                    tenant_id=tenant_id,
                    issuer_ruc=issuer_ruc,
                    environment=environment,
                    document_type=document_type,
                    series=series,
                    next_number=next_number,
                    enabled=enabled,
                )
            )
        else:
            row.next_number = max(row.next_number, next_number)
            row.enabled = enabled or row.enabled
        db.flush()
        applied += 1

    return applied


def _apply_series_seed(db, *, tenant_id: str, created_by: str) -> None:
    seed = _load_series_seed()
    if not seed:
        return

    provision_tenant_defaults(db=db, tenant_id=tenant_id, created_by=created_by)
    db.flush()

    documents = _apply_document_series(
        db,
        tenant_id=tenant_id,
        created_by=created_by,
        items=list(seed.get("document_series") or []),
    )
    gre = _apply_gre_series(
        db,
        tenant_id=tenant_id,
        items=list(seed.get("gre_series") or []),
    )
    print(
        f"[backend] series seeded: {documents} document, {gre} GRE",
        flush=True,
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

    with session_factory() as db:
        _apply_series_seed(
            db,
            tenant_id=seeded["tenant_id"],
            created_by=seeded["user_id"],
        )
        db.commit()


if __name__ == "__main__":
    main()
