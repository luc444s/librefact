from __future__ import annotations

import os
from typing import Never

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    require_permission,
)
from systutor.kernel.tenants.context import TenantContext

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.fiscal_environment import (
    consult_endpoint_for,
    endpoint_for,
    endpoints_by_environment,
    get_fiscal_environment,
    set_fiscal_environment,
)
from plugins.configuracion.backend.schemas import (
    DocumentSeriesCreateRequest,
    DocumentSeriesRead,
    DocumentSeriesUpdateRequest,
    FiscalEnvironmentEndpoints,
    FiscalEnvironmentRead,
    FiscalEnvironmentWrite,
)
from plugins.configuracion.backend.services import (
    create_document_series,
    list_document_series,
    update_document_series,
)

router = APIRouter(tags=["configuracion"])
DB_SESSION = Depends(get_db_session)
TENANT_CONTEXT = Depends(get_current_tenant_context)

REQUIRE_SERIES_READ = Depends(require_permission("configuracion.document_series.read"))
REQUIRE_SERIES_MANAGE = Depends(require_permission("configuracion.document_series.manage"))
REQUIRE_FISCAL_READ = Depends(require_permission("configuracion.fiscal_environment.read"))
REQUIRE_FISCAL_MANAGE = Depends(require_permission("configuracion.fiscal_environment.manage"))


def _fiscal_read(db: Session, tenant_id: str) -> FiscalEnvironmentRead:
    row = get_fiscal_environment(db, tenant_id)
    certificate = db.scalar(select(ConfigSunatCertificate).where(ConfigSunatCertificate.tenant_id == tenant_id))
    gre_ready = False
    if certificate is not None:
        try:
            from plugins.configuracion.backend import gre_credential_client
            gre_ready = bool(gre_credential_client.get_credentials(str(certificate.ruc), row.environment, tenant_id=tenant_id).get("configured"))
        except Exception:
            gre_ready = False
    return FiscalEnvironmentRead(
        environment=row.environment,
        endpoint=endpoint_for(row.environment),
        consult_endpoint=consult_endpoint_for(row.environment),
        endpoints={
            name: FiscalEnvironmentEndpoints(**values)
            for name, values in endpoints_by_environment().items()
        },
        production_allowed=os.getenv("LIBREFACT_ALLOW_PRODUCTION") == "1",
        production_confirmed_at=row.production_confirmed_at,
        certificate_configured=certificate is not None,
        gre_credentials_configured=gre_ready,
        updated_at=row.updated_at,
    )


def _raise_service_error(exc: Exception) -> Never:
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    raise exc


@router.get(
    "/billing/fiscal-environment",
    response_model=FiscalEnvironmentRead,
    dependencies=[REQUIRE_FISCAL_READ],
)
def read_fiscal_environment(
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> FiscalEnvironmentRead:
    result = _fiscal_read(db, tenant_context.current_tenant_id)
    db.commit()
    return result


@router.put(
    "/billing/fiscal-environment",
    response_model=FiscalEnvironmentRead,
    dependencies=[REQUIRE_FISCAL_MANAGE],
)
def update_fiscal_environment(
    payload: FiscalEnvironmentWrite,
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> FiscalEnvironmentRead:
    try:
        set_fiscal_environment(
            db,
            tenant_id=tenant_context.current_tenant_id,
            user_id=tenant_context.current_user_id,
            environment=payload.environment,
            confirm_production=payload.confirm_production,
        )
        db.commit()
        return _fiscal_read(db, tenant_context.current_tenant_id)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        _raise_service_error(exc)


@router.get(
    "/billing/document-series",
    response_model=list[DocumentSeriesRead],
    dependencies=[REQUIRE_SERIES_READ],
)
def get_document_series(
    document_type: str | None = Query(default=None),
    branch_id: str | None = Query(default=None),
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> list[DocumentSeriesRead]:
    items = list_document_series(
        db,
        tenant_id=tenant_context.current_tenant_id,
        document_type=document_type,
        branch_id=branch_id,
    )
    return [DocumentSeriesRead.model_validate(item) for item in items]


@router.post(
    "/billing/document-series",
    response_model=DocumentSeriesRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[REQUIRE_SERIES_MANAGE],
)
def post_document_series(
    payload: DocumentSeriesCreateRequest,
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> DocumentSeriesRead:
    try:
        item = create_document_series(
            db,
            tenant_id=tenant_context.current_tenant_id,
            user_id=tenant_context.current_user_id,
            payload=payload,
        )
        db.commit()
        db.refresh(item)
        return DocumentSeriesRead.model_validate(item)
    except Exception as exc:
        db.rollback()
        _raise_service_error(exc)


@router.put(
    "/billing/document-series/{series_id}",
    response_model=DocumentSeriesRead,
    dependencies=[REQUIRE_SERIES_MANAGE],
)
def put_document_series(
    series_id: str,
    payload: DocumentSeriesUpdateRequest,
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> DocumentSeriesRead:
    try:
        item = update_document_series(
            db,
            tenant_id=tenant_context.current_tenant_id,
            series_id=series_id,
            payload=payload,
        )
        db.commit()
        db.refresh(item)
        return DocumentSeriesRead.model_validate(item)
    except Exception as exc:
        db.rollback()
        _raise_service_error(exc)
