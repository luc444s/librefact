from __future__ import annotations

import base64
import json

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    require_permission,
)

from plugins.gre.backend.config import configured_environment
from plugins.gre.backend.errors import (
    GreConflict,
    GreNotFound,
    GreNotReady,
    GrePreflightNotReady,
)
from plugins.gre.backend.schemas import (
    ArtifactRead,
    DespatchCreate,
    DespatchRead,
    GreConfigRead,
    GrePreviewRead,
    SeriesCreate,
    SeriesRead,
)
from plugins.gre.backend.services import documents, series

router = APIRouter(prefix="/gre", tags=["gre"])
READ_SERIES = Depends(require_permission("gre.series.read"))
MANAGE_SERIES = Depends(require_permission("gre.series.manage"))
READ_DESPATCH = Depends(require_permission("gre.despatch.read"))
MANAGE_DESPATCH = Depends(require_permission("gre.despatch.manage"))


@router.get("/config", response_model=GreConfigRead, dependencies=[READ_SERIES])
def get_config(db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)) -> GreConfigRead:
    """Expose the canonical tenant-scoped GRE environment as read-only."""
    return GreConfigRead(environment=configured_environment(db, tenant.current_tenant_id))


def _http_error(exc: Exception, *, rollback: bool = False) -> HTTPException:
    if isinstance(exc, GreNotFound):
        return HTTPException(404, str(exc))
    if isinstance(exc, (GreConflict, GreNotReady, GrePreflightNotReady)):
        return HTTPException(409, {"code": exc.code, "message": str(exc)})
    return HTTPException(422, str(exc))


@router.post("/series", response_model=SeriesRead, dependencies=[MANAGE_SERIES])
def create_series(
    payload: SeriesCreate,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        record = series.create_series(
            db,
            tenant_id=tenant.current_tenant_id,
            environment_value=configured_environment(db, tenant.current_tenant_id),
            document_type=payload.document_type,
            series=payload.series,
            next_number=payload.next_number,
            enabled=payload.enabled,
        )
        db.commit()
        return record
    except (GreConflict, GreNotReady, GrePreflightNotReady, ValueError) as exc:
        db.rollback()
        raise _http_error(exc) from exc


@router.get("/series", response_model=list[SeriesRead], dependencies=[READ_SERIES])
def list_series(
    environment: str | None = None,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    return series.list_series(
        db, tenant_id=tenant.current_tenant_id, environment_value=environment
    )


@router.post("/despatches", response_model=DespatchRead, dependencies=[MANAGE_DESPATCH])
def create_despatch(
    payload: DespatchCreate,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1),
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        document = documents.create_document(
            db,
            tenant_id=tenant.current_tenant_id,
            idempotency_key=idempotency_key,
            request=payload.model_dump(mode="json", exclude_none=True),
            emit=payload.emit,
        )
        db.commit()
        return document
    except (GreConflict, GreNotFound, GreNotReady, GrePreflightNotReady, ValueError) as exc:
        db.rollback()
        raise _http_error(exc) from exc


@router.get("/despatches", response_model=list[DespatchRead], dependencies=[READ_DESPATCH])
def list_despatches(
    environment: str | None = None,
    document_type: str | None = None,
    transport_status: str | None = None,
    tax_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    return documents.list_documents(
        db,
        tenant_id=tenant.current_tenant_id,
        environment=environment,
        document_type=document_type,
        transport_status=transport_status,
        tax_status=tax_status,
        limit=min(max(limit, 1), 100),
        offset=max(offset, 0),
    )


@router.get("/despatches/{document_id}", response_model=DespatchRead, dependencies=[READ_DESPATCH])
def read_despatch(
    document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    document = documents.get_document(
        db, tenant_id=tenant.current_tenant_id, document_id=document_id
    )
    if document is None:
        raise HTTPException(404, "Guía GRE no encontrada")
    return document


@router.get(
    "/despatches/{document_id}/preview",
    response_model=GrePreviewRead,
    dependencies=[READ_DESPATCH],
)
def read_despatch_preview(
    document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    """Return the persisted document with its snapshot, read-only."""
    document = documents.get_document(
        db, tenant_id=tenant.current_tenant_id, document_id=document_id
    )
    if document is None:
        raise HTTPException(404, "Guía GRE no encontrada")
    return GrePreviewRead(
        document=DespatchRead.model_validate(document),
        guide=json.loads(document.snapshot_json),
    )


@router.post(
    "/despatches/{document_id}/emit",
    response_model=DespatchRead,
    dependencies=[MANAGE_DESPATCH],
)
def emit_despatch(
    document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        document = documents.emit_document(
            db, tenant_id=tenant.current_tenant_id, document_id=document_id
        )
        db.commit()
        return document
    except (GreConflict, GreNotFound, GreNotReady, GrePreflightNotReady, ValueError) as exc:
        db.rollback()
        raise _http_error(exc) from exc


@router.post(
    "/despatches/{document_id}/resend",
    response_model=DespatchRead,
    dependencies=[MANAGE_DESPATCH],
)
def resend_despatch(
    document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        document = documents.resend_document(
            db, tenant_id=tenant.current_tenant_id, document_id=document_id
        )
        db.commit()
        return document
    except (GreConflict, GreNotFound, GreNotReady, GrePreflightNotReady, ValueError) as exc:
        db.rollback()
        raise _http_error(exc) from exc


@router.post(
    "/despatches/{document_id}/reconcile",
    response_model=DespatchRead,
    dependencies=[MANAGE_DESPATCH],
)
def reconcile_despatch(
    document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        document = documents.reconcile_document(
            db, tenant_id=tenant.current_tenant_id, document_id=document_id
        )
        db.commit()
        return document
    except (GreConflict, GreNotFound, GreNotReady, GrePreflightNotReady, ValueError) as exc:
        db.rollback()
        raise _http_error(exc) from exc


@router.get(
    "/despatches/{document_id}/artifacts/{kind}",
    response_model=ArtifactRead,
    dependencies=[READ_DESPATCH],
)
def read_artifact(
    document_id: str,
    kind: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    document = documents.get_document(
        db, tenant_id=tenant.current_tenant_id, document_id=document_id
    )
    found = documents.artifact(document, kind) if document is not None else None
    if not found:
        raise HTTPException(404, "Artefacto GRE no encontrado")
    filename, mime_type, raw = found
    return ArtifactRead(
        filename=filename,
        mime_type=mime_type,
        content_base64=base64.b64encode(raw).decode(),
    )
