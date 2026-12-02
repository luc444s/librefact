from __future__ import annotations

import base64
from typing import Never

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission
from systutor.kernel.tenants.context import TenantContext

from plugins.configuracion.backend import certificate_client
from plugins.configuracion.backend.certificate_client import (
    CertificateAdapterRejected,
    CertificateAdapterUnavailable,
)
from plugins.configuracion.backend.certificate_schemas import CertificateMetadataRead
from plugins.configuracion.backend.certificate_services import (
    CertificateCompensationFailed,
    CertificateConflict,
    CertificateMetadataWriteFailed,
    CertificateValidationError,
    delete_certificate,
    get_certificate,
    import_certificate,
)

certificate_router = APIRouter(tags=["configuracion"])
DB_SESSION = Depends(get_db_session)
TENANT_CONTEXT = Depends(get_current_tenant_context)

REQUIRE_CERTIFICATE_READ = Depends(require_permission("configuracion.certificate.read"))
REQUIRE_CERTIFICATE_MANAGE = Depends(require_permission("configuracion.certificate.manage"))

MAX_CERTIFICATE_BYTES = 5 * 1024 * 1024


def _raise_certificate_error(exc: Exception) -> Never:
    if isinstance(exc, CertificateValidationError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, CertificateAdapterRejected):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.error_code, "message": str(exc)},
        ) from exc
    if isinstance(exc, CertificateConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "RUC_ALREADY_OWNED", "message": str(exc)},
        ) from exc
    if isinstance(exc, CertificateAdapterUnavailable):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "ADAPTER_UNAVAILABLE", "message": str(exc)},
        ) from exc
    if isinstance(exc, CertificateCompensationFailed):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "COMPENSATION_FAILED", "message": str(exc)},
        ) from exc
    if isinstance(exc, CertificateMetadataWriteFailed):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "METADATA_WRITE_FAILED", "message": str(exc)},
        ) from exc
    raise exc


@certificate_router.get(
    "/billing/certificate",
    response_model=CertificateMetadataRead | None,
    dependencies=[REQUIRE_CERTIFICATE_READ],
)
def get_billing_certificate(
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> CertificateMetadataRead | None:
    row = get_certificate(db, tenant_id=tenant_context.current_tenant_id)
    return CertificateMetadataRead.model_validate(row) if row is not None else None


@certificate_router.put(
    "/billing/certificate",
    response_model=CertificateMetadataRead,
    dependencies=[REQUIRE_CERTIFICATE_MANAGE],
)
def put_billing_certificate(
    file: UploadFile = File(...),
    password: str = Form(...),
    ruc: str = Form(...),
    sol_user: str = Form(...),
    sol_password: str = Form(...),
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> CertificateMetadataRead:
    filename = file.filename or "certificate.p12"
    if not filename.lower().endswith((".p12", ".pfx")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE_TYPE", "message": "Solo se aceptan archivos .p12 o .pfx."},
        )

    content = file.file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "EMPTY_FILE", "message": "El archivo está vacío."},
        )
    if len(content) > MAX_CERTIFICATE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "FILE_TOO_LARGE", "message": "El archivo supera los 5 MB."},
        )
    if len(ruc) != 11 or not ruc.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_RUC", "message": "El RUC debe tener 11 dígitos."},
        )

    try:
        row = import_certificate(
            db,
            tenant_id=tenant_context.current_tenant_id,
            filename=filename,
            p12_base64=base64.b64encode(content).decode("ascii"),
            password=password,
            ruc=ruc,
            sol_user=sol_user,
            sol_password=sol_password,
            client=certificate_client,
        )
        db.commit()
        db.refresh(row)
        return CertificateMetadataRead.model_validate(row)
    except Exception as exc:
        db.rollback()
        _raise_certificate_error(exc)


@certificate_router.delete(
    "/billing/certificate",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[REQUIRE_CERTIFICATE_MANAGE],
)
def delete_billing_certificate(
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> Response:
    try:
        delete_certificate(
            db,
            tenant_id=tenant_context.current_tenant_id,
            client=certificate_client,
        )
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except Exception as exc:
        db.rollback()
        _raise_certificate_error(exc)
