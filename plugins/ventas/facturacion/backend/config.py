from __future__ import annotations

SUPPORTED_ENVIRONMENTS = ("BETA", "PRODUCTION")


class SunatConfigurationError(RuntimeError):
    """Raised when the deployment SUNAT environment is missing or invalid."""


def configured_environment(db=None, tenant_id: str | None = None) -> str:
    """Resolve tenant configuration; BETA fallback is only for isolated setup/tests."""
    if db is None or not tenant_id:
        return "BETA"
    from plugins.configuracion.backend.fiscal_environment import resolve_fiscal_environment
    return resolve_fiscal_environment(db, tenant_id)
