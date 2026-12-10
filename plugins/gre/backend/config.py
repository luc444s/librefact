from __future__ import annotations

GRE_ENVIRONMENTS = {
    "BETA",
    "PRODUCTION",
    "LOCAL_MOCK",
    "NUBEFACT_SANDBOX",
    "SUNAT_PRODUCTION",
}


def configured_environment(db=None, tenant_id: str | None = None) -> str:
    """Resolve canonical tenant configuration; env vars never select a destination."""
    if db is None or not tenant_id:
        return "BETA"
    from plugins.configuracion.backend.fiscal_environment import resolve_fiscal_environment
    return resolve_fiscal_environment(db, tenant_id)
