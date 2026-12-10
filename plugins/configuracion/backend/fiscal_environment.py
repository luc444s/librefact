from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from plugins.configuracion.backend.models import ConfigFiscalEnvironment

FISCAL_ENVIRONMENTS = ("BETA", "PRODUCTION")
BETA_ENDPOINT = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService"
PRODUCTION_ENDPOINT = "https://e-factura.sunat.gob.pe/ol-ti-itcpfegem/billService"
BETA_CONSULT_ENDPOINT = "https://e-beta.sunat.gob.pe/ol-it-wsconscpegem-beta/billConsultService"
PRODUCTION_CONSULT_ENDPOINT = "https://e-factura.sunat.gob.pe/ol-it-wsconscpegem/billConsultService"


def resolve_fiscal_environment(db: Session, tenant_id: str) -> str:
    """Resolve the sole tenant-scoped fiscal environment, never from process env."""
    # Unit-test/bootstrap databases may not have run Configuración migrations yet.
    # This compatibility path is fixed BETA and never consults deployment env vars.
    if "cfg_fiscal_environment" not in inspect(db.get_bind()).get_table_names():
        return "BETA"
    row = db.scalar(select(ConfigFiscalEnvironment).where(ConfigFiscalEnvironment.tenant_id == tenant_id))
    if row is None:
        row = ConfigFiscalEnvironment(tenant_id=tenant_id, environment="BETA")
        db.add(row)
        db.flush()
    value = str(row.environment).upper()
    if value not in FISCAL_ENVIRONMENTS:
        raise RuntimeError("Configuración fiscal inválida")
    return value


def get_fiscal_environment(db: Session, tenant_id: str) -> ConfigFiscalEnvironment:
    resolve_fiscal_environment(db, tenant_id)
    return db.scalar(select(ConfigFiscalEnvironment).where(ConfigFiscalEnvironment.tenant_id == tenant_id))


def set_fiscal_environment(
    db: Session, *, tenant_id: str, user_id: str, environment: str, confirm_production: bool
) -> ConfigFiscalEnvironment:
    value = environment.strip().upper()
    if value not in FISCAL_ENVIRONMENTS:
        raise ValueError("El entorno fiscal debe ser BETA o PRODUCTION")
    if value == "PRODUCTION":
        if not confirm_production:
            raise ValueError("Producción requiere confirmación explícita")
        if os.getenv("LIBREFACT_ALLOW_PRODUCTION") != "1":
            raise PermissionError("Producción no está habilitada en este despliegue")
    row = get_fiscal_environment(db, tenant_id)
    row.environment = value
    row.updated_by = user_id
    row.production_confirmed_at = datetime.now(UTC) if value == "PRODUCTION" else None
    # Keep the compatibility cache aligned; business flows still resolve this table.
    if "nubefact_integrations" in inspect(db.get_bind()).get_table_names():
        model = _nubefact_model()
        db.execute(update(model).where(model.tenant_id == tenant_id).values(environment=value))
    db.flush()
    return row


def _nubefact_model() -> Any:
    from plugins.nubefact_compat.backend.models import NubefactIntegration
    return NubefactIntegration


def endpoint_for(environment: str) -> str:
    return PRODUCTION_ENDPOINT if environment == "PRODUCTION" else BETA_ENDPOINT


def consult_endpoint_for(environment: str) -> str:
    return (
        PRODUCTION_CONSULT_ENDPOINT
        if environment == "PRODUCTION"
        else BETA_CONSULT_ENDPOINT
    )


def endpoints_for(environment: str) -> dict[str, str]:
    return {
        "emission": endpoint_for(environment),
        "consult": consult_endpoint_for(environment),
    }


def endpoints_by_environment() -> dict[str, dict[str, str]]:
    return {value: endpoints_for(value) for value in FISCAL_ENVIRONMENTS}
