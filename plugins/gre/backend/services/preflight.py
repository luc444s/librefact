from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from plugins.configuracion.backend import gre_credential_client as default_client
from plugins.configuracion.backend.gre_credential_services import (
    GreCredentialConfigurationError,
    normalize_environment,
    resolve_tenant_ruc,
)
from plugins.configuracion.backend.gre_credential_services import (
    preflight as credential_preflight,
)
from plugins.gre.backend.errors import GrePreflightNotReady


def environment(value: str) -> str:
    try:
        return normalize_environment(value)
    except GreCredentialConfigurationError as exc:
        raise GrePreflightNotReady(str(exc), code=exc.code) from exc


def tenant_ruc(db: Session, tenant_id: str) -> str:
    try:
        return resolve_tenant_ruc(db, tenant_id)
    except GreCredentialConfigurationError as exc:
        raise GrePreflightNotReady(str(exc), code=exc.code) from exc


def require_ready(
    db: Session,
    *,
    tenant_id: str,
    environment_value: str,
    client: Any | None = None,
) -> tuple[str, str]:
    """Return the certificate-derived RUC and normalized environment.

    Raises before any series or document is created when the 0058 preflight is
    not READY. The check is side-effect free and never leaks credentials.
    """
    env = environment(environment_value)
    try:
        result = credential_preflight(
            db,
            tenant_id=tenant_id,
            environment=env,
            client=client or default_client,
        )
    except GreCredentialConfigurationError as exc:
        raise GrePreflightNotReady(str(exc), code=exc.code) from exc
    if result.get("status") != "READY":
        raise GrePreflightNotReady(
            "El preflight GRE no está listo para emitir.",
            code=str(result.get("code") or "PREFLIGHT_NOT_READY"),
        )
    return tenant_ruc(db, tenant_id), env
