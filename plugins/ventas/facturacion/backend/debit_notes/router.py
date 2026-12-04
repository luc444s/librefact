import base64
from fastapi import APIRouter,Depends,Header,HTTPException
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context,require_permission
from . import service
from .schemas import ArtifactRead,DebitNoteCreate,DebitNoteRead
from plugins.ventas.facturacion.backend.schemas.preview import FiscalDocumentPreviewRead
from plugins.ventas.facturacion.backend.services import document_preview
router=APIRouter(prefix="/fiscal/debit-notes",tags=["ventas-notas-debito"])
READ=Depends(require_permission("ventas.order.read")); MANAGE=Depends(require_permission("ventas.order.manage"))
@router.post("",response_model=DebitNoteRead,dependencies=[MANAGE])
def create(payload:DebitNoteCreate,idempotency_key:str=Header(alias="Idempotency-Key"),db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    try: note=service.create(db,tenant_id=tenant.current_tenant_id,idempotency_key=idempotency_key,request=payload.model_dump(mode="json",exclude_none=True)); db.commit(); return note
    except service.ConflictError as exc: db.rollback(); raise HTTPException(409,str(exc)) from exc
    except LookupError as exc: db.rollback(); raise HTTPException(404,str(exc)) from exc
    except ValueError as exc: db.rollback(); raise HTTPException(422,str(exc)) from exc
@router.get("",response_model=list[DebitNoteRead],dependencies=[READ])
def list_all(affected_document_id:str|None=None,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)): return service.list_notes(db,tenant.current_tenant_id,affected_document_id)
@router.get("/context/{emission_id}",dependencies=[READ])
def context(emission_id:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    try:return service.context(db,tenant.current_tenant_id,emission_id)
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
@router.get("/{note_id}/preview",response_model=FiscalDocumentPreviewRead,dependencies=[READ])
def preview(note_id:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    try:return document_preview.debit_note_preview(db,tenant_id=tenant.current_tenant_id,note_id=note_id)
    except document_preview.PreviewNotFound as exc: raise HTTPException(404,str(exc)) from exc
    except document_preview.PreviewError as exc: raise HTTPException(409,{"code":exc.code,"message":str(exc)}) from exc
@router.get("/{note_id}",response_model=DebitNoteRead,dependencies=[READ])
def read(note_id:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    note=service.get(db,tenant.current_tenant_id,note_id)
    if not note: raise HTTPException(404,"Nota no encontrada")
    return note
@router.get("/{note_id}/artifacts/{kind}",response_model=ArtifactRead,dependencies=[READ])
def artifact(note_id:str,kind:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    found=service.artifact(service.get(db,tenant.current_tenant_id,note_id),kind)
    if not found: raise HTTPException(404,"Artefacto no encontrado")
    name,mime,raw=found; return ArtifactRead(filename=name,mime_type=mime,content_base64=base64.b64encode(raw).decode())
@router.post("/{note_id}/reconcile",response_model=DebitNoteRead,dependencies=[MANAGE])
def reconcile(note_id:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    try: note=service.reconcile(db,tenant.current_tenant_id,note_id); db.commit(); return note
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except ValueError as exc: raise HTTPException(409,str(exc)) from exc
@router.post("/{note_id}/repair-artifacts",response_model=DebitNoteRead,dependencies=[MANAGE])
def repair(note_id:str,db:Session=Depends(get_db_session),tenant=Depends(get_current_tenant_context)):
    try: note=service.repair(db,tenant.current_tenant_id,note_id); db.commit(); return note
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except ValueError as exc: raise HTTPException(409,str(exc)) from exc
