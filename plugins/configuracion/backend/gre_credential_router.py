from __future__ import annotations

from typing import Any, Never

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from pydantic import ValidationError
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission
from systutor.kernel.tenants.context import TenantContext

from plugins.configuracion.backend import gre_credential_client
from plugins.configuracion.backend.gre_credential_client import GreCredentialAdapterError
from plugins.configuracion.backend.gre_credential_schemas import GreCredentialMetadata, GreCredentialVerification, GreCredentialWrite, GrePreflight
from plugins.configuracion.backend.gre_credential_services import GreCredentialConfigurationError, delete_credentials, get_metadata, preflight, put_credentials, verify_credentials

gre_credential_router = APIRouter(tags=["configuracion"])
DB = Depends(get_db_session)
TENANT = Depends(get_current_tenant_context)
READ = Depends(require_permission("configuracion.gre_credentials.read"))
MANAGE = Depends(require_permission("configuracion.gre_credentials.manage"))


def _raise(exc: Exception) -> Never:
    if isinstance(exc, GreCredentialConfigurationError):
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": str(exc)}) from exc
    if isinstance(exc, GreCredentialAdapterError):
        raise HTTPException(status_code=502, detail={"code": exc.code, "message": str(exc)}) from exc
    raise exc


@gre_credential_router.get("/billing/gre-credentials/{environment}", response_model=GreCredentialMetadata, dependencies=[READ])
def get_gre_credentials(environment: str, tenant_context: TenantContext = TENANT, db: Session = DB) -> GreCredentialMetadata:
    try:
        return GreCredentialMetadata.model_validate(get_metadata(db, tenant_id=tenant_context.current_tenant_id, environment=environment, client=gre_credential_client))
    except Exception as exc:
        _raise(exc)


@gre_credential_router.put("/billing/gre-credentials/{environment}", response_model=GreCredentialMetadata, dependencies=[MANAGE])
def put_gre_credentials(environment: str, payload: Any = Body(...), tenant_context: TenantContext = TENANT, db: Session = DB) -> GreCredentialMetadata:
    # Accept a raw body so FastAPI never echoes a rejected secret in a 422 payload.
    try:
        body = GreCredentialWrite.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_CREDENTIALS", "message": "Las credenciales GRE no son válidas."},
        ) from exc
    try:
        result = put_credentials(db, tenant_id=tenant_context.current_tenant_id, environment=environment, client_id=body.client_id, client_secret=body.client_secret, client=gre_credential_client)
        return GreCredentialMetadata.model_validate(result)
    except Exception as exc:
        _raise(exc)


@gre_credential_router.delete("/billing/gre-credentials/{environment}", status_code=204, dependencies=[MANAGE])
def delete_gre_credentials(environment: str, tenant_context: TenantContext = TENANT, db: Session = DB) -> Response:
    try:
        delete_credentials(db, tenant_id=tenant_context.current_tenant_id, environment=environment, client=gre_credential_client)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except Exception as exc:
        _raise(exc)


@gre_credential_router.get("/billing/gre-credentials/{environment}/preflight", response_model=GrePreflight, dependencies=[READ])
def get_gre_preflight(environment: str, tenant_context: TenantContext = TENANT, db: Session = DB) -> GrePreflight:
    try:
        return GrePreflight.model_validate(preflight(db, tenant_id=tenant_context.current_tenant_id, environment=environment, client=gre_credential_client))
    except Exception as exc:
        _raise(exc)


@gre_credential_router.post("/billing/gre-credentials/{environment}/verify", response_model=GreCredentialVerification, dependencies=[MANAGE])
def verify_gre_credentials(environment: str, tenant_context: TenantContext = TENANT, db: Session = DB) -> GreCredentialVerification:
    try:
        result = verify_credentials(db, tenant_id=tenant_context.current_tenant_id, environment=environment, client=gre_credential_client)
        return GreCredentialVerification.model_validate(result)
    except Exception as exc:
        _raise(exc)
