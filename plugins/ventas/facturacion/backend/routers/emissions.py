from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.audit.service import record_audit
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    require_permission,
)

from plugins.ventas.facturacion.backend.schemas import (
    FiscalDocumentPreviewRead,
    FiscalEmissionPageRead,
    FiscalEmissionRead,
    FiscalPublicLinks,
    Reissue3111Request,
    Reissue3111Response,
    RetryEmissionRequest,
)
from plugins.ventas.facturacion.backend.services import (
    artifact_archive,
    document_preview,
    emission_purge,
    emissions,
    reissue,
)

def _emission_read(db: Session, tenant_id: str, emission) -> FiscalEmissionRead:
    data = FiscalEmissionRead.model_validate(emission)
    links = artifact_archive.public_links_for_emission(
        db, tenant_id=tenant_id, emission_id=emission.id
    )
    return data.model_copy(update={"public_links": FiscalPublicLinks(**links)})


def _emission_page(
    db: Session, tenant_id: str, items: list, total: int, limit: int, offset: int
) -> dict:
    ids = [item.id for item in items]
    link_map = artifact_archive.public_links_for_emissions(
        db, tenant_id=tenant_id, emission_ids=ids
    )
    enriched = [
        FiscalEmissionRead.model_validate(item).model_copy(
            update={
                "public_links": FiscalPublicLinks(
                    **link_map.get(item.id, {"pdf": None, "xml": None, "cdr": None})
                )
            }
        )
        for item in items
    ]
    return {"items": enriched, "total": total, "limit": limit, "offset": offset}


router = APIRouter(prefix="/emissions", tags=["ventas-emisiones"])

_PROJECT_ROOT = Path(__file__).resolve().parents[5]

DB_SESSION = Depends(get_db_session)
TENANT_CONTEXT = Depends(get_current_tenant_context)
REQUIRE_EMISSION_READ = Depends(require_permission("ventas.order.read"))
REQUIRE_EMISSION_MANAGE = Depends(require_permission("ventas.order.manage"))


@router.get("", response_model=FiscalEmissionPageRead, dependencies=[REQUIRE_EMISSION_READ])
def list_emissions_endpoint(
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
    emit_status: str | None = None,
    document_type: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    items, total = emissions.list_emissions(
        db,
        tenant_id=tenant_context.current_tenant_id,
        status=emit_status,
        document_type=document_type,
        limit=limit,
        offset=offset,
    )
    return _emission_page(
        db,
        tenant_context.current_tenant_id,
        items,
        total,
        limit,
        offset,
    )


@router.post(
    "/reissue-3111",
    response_model=Reissue3111Response,
    dependencies=[REQUIRE_EMISSION_MANAGE],
)
def reissue_3111_endpoint(
    payload: Reissue3111Request,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> Reissue3111Response:
    tenant_id = tenant_context.current_tenant_id
    try:
        if payload.dry_run:
            result = reissue.dry_run_reissue_3111(
                db,
                tenant_id=tenant_id,
                emission_id=payload.emission_id,
                limit=payload.limit,
                confirm_reuse_correlative=payload.confirm_reuse_correlative,
            )
        else:
            result = reissue.reissue_3111_batch(
                db,
                tenant_id=tenant_id,
                emission_id=payload.emission_id,
                limit=payload.limit,
                confirm_reuse_correlative=payload.confirm_reuse_correlative,
            )
    except reissue.ReissueConflictError as exc:
        if hasattr(db, "rollback"):
            db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return Reissue3111Response.model_validate(result)


@router.get("/{emission_id}", response_model=FiscalEmissionRead, dependencies=[REQUIRE_EMISSION_READ])
def get_emission_endpoint(
    emission_id: str,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> FiscalEmissionRead:
    emission = emissions.get_emission(
        db, tenant_id=tenant_context.current_tenant_id, emission_id=emission_id
    )
    if emission is None:
        raise HTTPException(status_code=404, detail="Emisión no encontrada")
    return _emission_read(db, tenant_context.current_tenant_id, emission)


@router.get("/{emission_id}/preview", response_model=FiscalDocumentPreviewRead, dependencies=[REQUIRE_EMISSION_READ])
def preview_emission_endpoint(
    emission_id: str,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> FiscalDocumentPreviewRead:
    try:
        return document_preview.emission_preview(
            db,
            tenant_id=tenant_context.current_tenant_id,
            emission_id=emission_id,
        )
    except document_preview.PreviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except document_preview.PreviewError as exc:
        raise HTTPException(
            status_code=409, detail={"code": exc.code, "message": str(exc)}
        ) from exc


@router.get("/{emission_id}/zip", dependencies=[REQUIRE_EMISSION_READ])
def download_emission_zip_endpoint(
    emission_id: str,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> dict[str, str]:
    emission = emissions.get_emission(
        db, tenant_id=tenant_context.current_tenant_id, emission_id=emission_id
    )
    if emission is None or not emission.cdr_zip_path:
        raise HTTPException(status_code=404, detail="ZIP CDR no encontrado")

    storage_path = (_PROJECT_ROOT / emission.cdr_zip_path).resolve()
    project_root = _PROJECT_ROOT.resolve()
    if project_root not in storage_path.parents or not storage_path.is_file():
        raise HTTPException(status_code=404, detail="ZIP CDR no encontrado")

    return {
        "filename": storage_path.name,
        "mime_type": "application/zip",
        "content_base64": base64.b64encode(storage_path.read_bytes()).decode("ascii"),
    }


@router.get("/{emission_id}/xml", dependencies=[REQUIRE_EMISSION_READ])
def download_emission_xml_endpoint(
    emission_id: str,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> dict[str, str]:
    emission = emissions.get_emission(db, tenant_id=tenant_context.current_tenant_id, emission_id=emission_id)
    if emission is None or not emission.xml_path or not emission.xml_signed_hash:
        raise HTTPException(status_code=404, detail="XML firmado no encontrado")
    storage_root = (_PROJECT_ROOT / "storage" / "sunat" / "xml").resolve()
    storage_path = (_PROJECT_ROOT / emission.xml_path).resolve()
    if storage_root not in storage_path.parents or not storage_path.is_file():
        raise HTTPException(status_code=404, detail="XML firmado no encontrado")
    content = storage_path.read_bytes()
    if hashlib.sha256(content).hexdigest() != emission.xml_signed_hash:
        raise HTTPException(status_code=409, detail="XML firmado no coincide con su hash")
    return {"filename": storage_path.name, "mime_type": "application/xml", "content_base64": base64.b64encode(content).decode("ascii")}


@router.post("/{emission_id}/retry", response_model=FiscalEmissionRead, dependencies=[REQUIRE_EMISSION_MANAGE])
def retry_emission_endpoint(
    emission_id: str,
    payload: RetryEmissionRequest | None = None,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> FiscalEmissionRead:
    try:
        emission = emissions.retry_emission(
            db, tenant_id=tenant_context.current_tenant_id, emission_id=emission_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return _emission_read(db, tenant_context.current_tenant_id, emission)


@router.delete("/{emission_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[REQUIRE_EMISSION_MANAGE])
def purge_emission_endpoint(
    emission_id: str,
    request: Request,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> None:
    try:
        summary = emission_purge.purge_beta_emission(
            db, tenant_id=tenant_context.current_tenant_id, emission_id=emission_id
        )
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except emission_purge.EmissionPurgeError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit(
        db,
        tenant_id=tenant_context.current_tenant_id,
        branch_id=tenant_context.current_branch_id,
        actor_user_id=tenant_context.current_user_id,
        actor_type="user",
        module="ventas.facturacion",
        action="EMISSION_BETA_PURGED",
        entity_type="FiscalEmission",
        entity_id=emission_id,
        result="success",
        correlation_id=getattr(request.state, "correlation_id", None),
        request_id=getattr(request.state, "request_id", None),
        details=summary,
        validate_scope=False,
    )
    db.commit()
