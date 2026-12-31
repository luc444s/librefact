from __future__ import annotations

from typing import Never

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    require_permission,
)
from systutor.kernel.tenants.context import TenantContext

from plugins.configuracion.backend.r2_archive_client import (
    R2BackfillInProgressError,
    R2ControlInvalidResponseError,
    R2ControlUnavailableError,
)
from plugins.configuracion.backend.r2_archive_schemas import (
    R2ArchiveStatus,
    R2BackfillStart,
    R2BackfillStatus,
    R2ConnectionCheck,
    R2PdfSyncResult,
    R2RetryFailedResult,
)
from plugins.configuracion.backend.r2_archive_services import (
    R2ArchiveDisabledError,
    backfill_status,
    check_connection,
    get_status,
    retry_failed,
    start_backfill,
    sync_pdfs,
)

r2_archive_router = APIRouter(tags=["configuracion"])
DB = Depends(get_db_session)
TENANT = Depends(get_current_tenant_context)
READ = Depends(require_permission("configuracion.r2_archive.read"))
MANAGE = Depends(require_permission("configuracion.r2_archive.manage"))

BASE = "/billing/r2-archive"


def _raise(exc: Exception) -> Never:
    if isinstance(exc, R2ArchiveDisabledError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, R2BackfillInProgressError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, R2ControlUnavailableError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, R2ControlInvalidResponseError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    raise exc


@r2_archive_router.get(f"{BASE}/status", response_model=R2ArchiveStatus, dependencies=[READ])
def read_r2_archive_status(
    tenant_context: TenantContext = TENANT,
    db: Session = DB,
) -> R2ArchiveStatus:
    result = get_status(db, tenant_id=tenant_context.current_tenant_id)
    return R2ArchiveStatus.model_validate(result)


@r2_archive_router.post(f"{BASE}/check", response_model=R2ConnectionCheck, dependencies=[MANAGE])
def post_r2_archive_check() -> R2ConnectionCheck:
    try:
        return R2ConnectionCheck.model_validate(check_connection())
    except (
        R2ArchiveDisabledError,
        R2ControlUnavailableError,
        R2ControlInvalidResponseError,
    ) as exc:
        _raise(exc)


@r2_archive_router.post(
    f"{BASE}/backfill",
    response_model=R2BackfillStart,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[MANAGE],
)
def post_r2_archive_backfill(
    tenant_context: TenantContext = TENANT,
) -> R2BackfillStart:
    try:
        return R2BackfillStart.model_validate(
            start_backfill(tenant_id=tenant_context.current_tenant_id)
        )
    except (
        R2ArchiveDisabledError,
        R2BackfillInProgressError,
        R2ControlUnavailableError,
        R2ControlInvalidResponseError,
    ) as exc:
        _raise(exc)


@r2_archive_router.get(
    f"{BASE}/backfill/status",
    response_model=R2BackfillStatus,
    dependencies=[READ],
)
def read_r2_archive_backfill_status() -> R2BackfillStatus:
    return R2BackfillStatus.model_validate(backfill_status())


@r2_archive_router.post(
    f"{BASE}/retry-failed",
    response_model=R2RetryFailedResult,
    dependencies=[MANAGE],
)
def post_r2_archive_retry_failed(
    tenant_context: TenantContext = TENANT,
    db: Session = DB,
) -> R2RetryFailedResult:
    try:
        result = retry_failed(db, tenant_id=tenant_context.current_tenant_id)
        db.commit()
        return R2RetryFailedResult.model_validate(result)
    except R2ArchiveDisabledError as exc:
        db.rollback()
        _raise(exc)


@r2_archive_router.post(
    f"{BASE}/sync-pdfs",
    response_model=R2PdfSyncResult,
    dependencies=[MANAGE],
)
def post_r2_archive_sync_pdfs(
    tenant_context: TenantContext = TENANT,
    db: Session = DB,
) -> R2PdfSyncResult:
    try:
        result = sync_pdfs(db, tenant_id=tenant_context.current_tenant_id)
        db.commit()
        return R2PdfSyncResult.model_validate(result)
    except R2ArchiveDisabledError as exc:
        db.rollback()
        _raise(exc)
