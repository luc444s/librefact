import base64
import logging
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission

from plugins.fiscal_annulments.backend.errors import AnnulmentConflict, AnnulmentNotFound
from plugins.fiscal_annulments.backend.preview import annulment_preview
from plugins.fiscal_annulments.backend.schemas import AnnulmentCreate, AnnulmentRead, ArtifactRead
from plugins.fiscal_annulments.backend.services import annulments
from plugins.fiscal_annulments.backend.services import adapter_client
from plugins.ventas.facturacion.backend.schemas.preview import FiscalDocumentPreviewRead
from plugins.ventas.facturacion.backend.services.document_preview import (
    PreviewError,
    PreviewNotFound,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/fiscal/annulments", tags=["fiscal-annulments"])
READ = Depends(require_permission("fiscal_annulments.documents.read"))
MANAGE = Depends(require_permission("fiscal_annulments.documents.manage"))


def _error(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, AnnulmentNotFound) else 409, {"code": exc.code, "message": str(exc)})


@router.post("", response_model=AnnulmentRead, dependencies=[MANAGE])
def create(payload: AnnulmentCreate, idempotency_key: str = Header(alias="Idempotency-Key", min_length=1),
           db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    try:
        return annulments.create_and_transmit(db, tenant_id=tenant.current_tenant_id, idempotency_key=idempotency_key, **payload.model_dump())
    except (AnnulmentConflict, AnnulmentNotFound) as exc:
        db.rollback(); raise _error(exc) from exc
    except adapter_client.PreTransportError as exc:
        db.rollback()
        raise HTTPException(
            503,
            {
                "code": "GREENTER_ADAPTER_UNAVAILABLE",
                "message": "El servicio Greenter no está disponible. No se envió la anulación.",
            },
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception("Fallo no controlado al solicitar una anulación fiscal")
        raise HTTPException(
            500,
            {
                "code": "FISCAL_ANNULMENT_INTERNAL_ERROR",
                "message": "No se pudo procesar la anulación fiscal. Revisa el registro del backend.",
            },
        ) from exc


@router.get("", response_model=list[AnnulmentRead], dependencies=[READ])
def list_annulments(
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    return annulments.list_for_tenant(db, tenant_id=tenant.current_tenant_id)


@router.get("/{annulment_id}", response_model=AnnulmentRead, dependencies=[READ])
def read(annulment_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    item = annulments.get(db, tenant_id=tenant.current_tenant_id, annulment_id=annulment_id)
    if item is None: raise HTTPException(404, "Anulación fiscal no encontrada")
    return item


@router.get(
    "/by-original/{original_document_id}",
    response_model=AnnulmentRead | None,
    dependencies=[READ],
)
def read_by_original(
    original_document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    return annulments.get_by_original(
        db,
        tenant_id=tenant.current_tenant_id,
        original_document_id=original_document_id,
    )


@router.post(
    "/{annulment_id}/reconcile",
    response_model=AnnulmentRead,
    dependencies=[MANAGE],
)
def reconcile(
    annulment_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        return annulments.reconcile(
            db,
            tenant_id=tenant.current_tenant_id,
            annulment_id=annulment_id,
        )
    except (AnnulmentConflict, AnnulmentNotFound) as exc:
        db.rollback()
        raise _error(exc) from exc
    except adapter_client.PreTransportError as exc:
        db.rollback()
        raise HTTPException(503, "No se pudo consultar el ticket SUNAT") from exc


@router.get(
    "/{annulment_id}/preview",
    response_model=FiscalDocumentPreviewRead,
    dependencies=[READ],
)
def preview(
    annulment_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        return annulment_preview(
            db, tenant_id=tenant.current_tenant_id, annulment_id=annulment_id
        )
    except PreviewNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except PreviewError as exc:
        raise HTTPException(409, {"code": exc.code, "message": str(exc)}) from exc


@router.get("/{annulment_id}/artifacts/{kind}", response_model=ArtifactRead, dependencies=[READ])
def artifact(annulment_id: str, kind: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    item = annulments.get(db, tenant_id=tenant.current_tenant_id, annulment_id=annulment_id)
    value, digest = ((item.signed_xml_base64, item.xml_hash) if item and kind == "xml" else
                     (item.cdr_zip_base64, item.cdr_hash) if item and kind == "cdr" else (None, None))
    if not value or not digest: raise HTTPException(404, "Artefacto de anulación no encontrado")
    base64.b64decode(value, validate=True)
    return ArtifactRead(kind=kind, sha256=digest, content_base64=value)
