import base64
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission
from . import service
from .schemas import ArtifactRead, CreditNoteCreate, CreditNoteRead
from plugins.ventas.facturacion.backend.schemas.preview import FiscalDocumentPreviewRead
from plugins.ventas.facturacion.backend.services import document_preview

router = APIRouter(prefix="/fiscal", tags=["ventas-notas-credito"])
READ = Depends(require_permission("ventas.order.read")); MANAGE = Depends(require_permission("ventas.order.manage"))

@router.post("/credit-notes", response_model=CreditNoteRead, dependencies=[MANAGE])
def create_note(payload: CreditNoteCreate, idempotency_key: str = Header(alias="Idempotency-Key"), db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    try:
        request = payload.model_dump(mode="json", exclude_none=True)
        note = service.create(db, tenant_id=tenant.current_tenant_id, idempotency_key=idempotency_key, request=request); db.commit(); return note
    except service.ConflictError as exc: db.rollback(); raise HTTPException(409, str(exc)) from exc
    except LookupError as exc: db.rollback(); raise HTTPException(404, str(exc)) from exc
    except ValueError as exc: db.rollback(); raise HTTPException(422, str(exc)) from exc

@router.get("/credit-notes/balance/{affected_document_id}", dependencies=[READ])
def credit_note_balance(
    affected_document_id: str,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    try:
        result = service.balance(db, tenant_id=tenant.current_tenant_id, affected_emission_id=affected_document_id)
        db.commit()
        return result
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.get("/credit-notes", response_model=list[CreditNoteRead], dependencies=[READ])
def list_credit_notes(
    affected_document_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    return service.list_notes(
        db,
        tenant_id=tenant.current_tenant_id,
        affected_emission_id=affected_document_id,
        limit=min(max(limit, 1), 100),
        offset=max(offset, 0),
    )


@router.get("/notes/{note_id}/preview", response_model=FiscalDocumentPreviewRead, dependencies=[READ])
def read_note_preview(note_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    try:
        return document_preview.credit_note_preview(
            db, tenant_id=tenant.current_tenant_id, note_id=note_id
        )
    except document_preview.PreviewNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except document_preview.PreviewError as exc:
        raise HTTPException(409, {"code": exc.code, "message": str(exc)}) from exc


@router.get("/notes/{note_id}", response_model=CreditNoteRead, dependencies=[READ])
def read_note(note_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    note = service.get(db, tenant.current_tenant_id, note_id)
    if note is None: raise HTTPException(404, "Nota no encontrada")
    return note

@router.get("/notes/{note_id}/artifacts/{kind}", response_model=ArtifactRead, dependencies=[READ])
def read_artifact(note_id: str, kind: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    note = service.get(db, tenant.current_tenant_id, note_id)
    found = service.artifact(note, kind) if note else None
    if not found: raise HTTPException(404, "Artefacto no encontrado")
    name, mime, raw = found; return ArtifactRead(filename=name, mime_type=mime, content_base64=base64.b64encode(raw).decode())

@router.post("/notes/{note_id}/reconcile", response_model=CreditNoteRead, dependencies=[MANAGE])
def reconcile(note_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    try: result = service.reconcile(db, tenant.current_tenant_id, note_id); db.commit(); return result
    except LookupError as exc: raise HTTPException(404, str(exc)) from exc
    except ValueError as exc: raise HTTPException(409, str(exc)) from exc


@router.post(
    "/notes/{note_id}/repair-artifacts",
    response_model=CreditNoteRead,
    dependencies=[MANAGE],
    summary="Reconstruir artefactos de una nota ya aceptada sin reenviarla",
    description=(
        "Repara XML/CDR/PDF de una nota aceptada usando el snapshot fiscal y la "
        "respuesta SUNAT almacenada. Vuelve a firmar sin contactar a SUNAT y exige "
        "que el hash del XML reconstruido coincida con el hash aceptado. Nunca "
        "reenvía el documento ni reserva un nuevo correlativo."
    ),
)
def repair_artifacts(note_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    try: result = service.repair_artifacts(db, tenant.current_tenant_id, note_id); db.commit(); return result
    except LookupError as exc: db.rollback(); raise HTTPException(404, str(exc)) from exc
    except ValueError as exc: db.rollback(); raise HTTPException(409, str(exc)) from exc
