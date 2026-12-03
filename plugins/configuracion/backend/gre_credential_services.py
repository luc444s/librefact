from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate


class GreCredentialConfigurationError(Exception):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def normalize_environment(environment: str) -> str:
    value = environment.strip().upper()
    if value not in {"BETA", "PRODUCTION", "LOCAL_MOCK", "NUBEFACT_SANDBOX", "SUNAT_PRODUCTION"}:
        raise GreCredentialConfigurationError("El entorno GRE no es válido.", code="INVALID_ENVIRONMENT")
    return value


def resolve_tenant_ruc(db: Session, tenant_id: str) -> str:
    row = db.scalar(select(ConfigSunatCertificate).where(ConfigSunatCertificate.tenant_id == tenant_id))
    if row is None:
        raise GreCredentialConfigurationError("Configure primero el certificado SUNAT.", code="CERTIFICATE_NOT_CONFIGURED")
    return str(row.ruc)


def get_metadata(db: Session, *, tenant_id: str, environment: str, client: Any) -> dict:
    return client.get_credentials(
        resolve_tenant_ruc(db, tenant_id),
        normalize_environment(environment),
        tenant_id=tenant_id,
    )


def put_credentials(db: Session, *, tenant_id: str, environment: str, client_id: str, client_secret: str, client: Any) -> dict:
    ruc = resolve_tenant_ruc(db, tenant_id)
    return client.put_credentials(
        ruc,
        normalize_environment(environment),
        client_id,
        client_secret,
        tenant_id=tenant_id,
    )


def delete_credentials(db: Session, *, tenant_id: str, environment: str, client: Any) -> None:
    client.delete_credentials(
        resolve_tenant_ruc(db, tenant_id),
        normalize_environment(environment),
        tenant_id=tenant_id,
    )


def verify_credentials(db: Session, *, tenant_id: str, environment: str, client: Any) -> dict:
    return client.verify_credentials(
        resolve_tenant_ruc(db, tenant_id),
        normalize_environment(environment),
        tenant_id=tenant_id,
    )


def preflight(db: Session, *, tenant_id: str, environment: str, client: Any) -> dict:
    environment = normalize_environment(environment)
    row = db.scalar(select(ConfigSunatCertificate).where(ConfigSunatCertificate.tenant_id == tenant_id))
    if row is None:
        return {"status": "NOT_READY", "code": "CERTIFICATE_NOT_CONFIGURED"}
    expiry = getattr(row, "not_after", None)
    if not isinstance(expiry, datetime):
        return {"status": "NOT_READY", "code": "CERTIFICATE_UNREADABLE"}
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    if expiry <= datetime.now(UTC):
        return {"status": "NOT_READY", "code": "CERTIFICATE_EXPIRED"}
    sol_user = getattr(row, "sol_user", None)
    if not isinstance(sol_user, str) or not sol_user.strip():
        return {"status": "NOT_READY", "code": "SOL_CREDENTIALS_MISSING"}
    return client.preflight(str(row.ruc), environment, tenant_id=tenant_id)
