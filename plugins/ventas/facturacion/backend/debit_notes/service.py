import base64
import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.fiscal_queue.backend.services import queue as fiscal_queue
from plugins.ventas.facturacion.backend import fiscal_status
from plugins.ventas.facturacion.backend.config import configured_environment
from plugins.ventas.facturacion.backend.models import (
    FiscalDebitNote,
    FiscalDebitNoteItem,
    FiscalEmission,
    FiscalEmissionItem,
    FiscalSequence,
)
from plugins.ventas.facturacion.backend.services import adapter_client, artifact_archive

from .calculation import distribute, split_gross
from .catalog import CATALOG_VERSION, reason_rule

ROOT=Path(__file__).resolve().parents[5]

ADJUSTABLE_DOCUMENT_TYPES=("FACTURA","BOLETA")
ACCEPTED_SOURCE_STATUSES=("ACCEPTED","ACCEPTED_WITH_OBSERVATIONS")


def _affected_sunat_type(emission):
    return "03" if emission.document_type=="BOLETA" else "01"


def _validate_affected_series(emission,series):
    expected="B" if emission.document_type=="BOLETA" else "F"
    if not series.upper().startswith(expected):
        raise ValueError(f"La serie {series} no corresponde a una {emission.document_type.lower()}; debe empezar con {expected}.")

ARTIFACTS={"xml":("xml_base64","xml","application/xml"),"cdr":("cdr_zip_base64","zip","application/zip"),"pdf":("pdf_base64","pdf","application/pdf")}
class ConflictError(ValueError): pass
def canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def _save(note,kind,encoded):
    raw=base64.b64decode(encoded,validate=True); suffix=ARTIFACTS[kind][1]; rel=Path("storage/sunat/debit-notes")/note.environment/note.issuer_ruc/f"{note.series}-{note.number}"/f"{note.issuer_ruc}-08-{note.series}-{note.number}.{suffix}"
    target=ROOT/rel; target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(raw); setattr(note,f"{kind}_path",str(rel)); setattr(note,f"{kind}_hash",hashlib.sha256(raw).hexdigest())
def _render_note_pdf(note):
    try:
        from plugins.ventas.facturacion.backend.services import document_preview
        from plugins.ventas.facturacion.backend.services.fiscal_pdf import (
            render_fiscal_document_pdf,
        )
        from plugins.ventas.facturacion.backend.services.fiscal_qr import (
            digest_value_from_xml_path,
        )
        snapshot=json.loads(note.snapshot_json) if note.snapshot_json else {}
        digest_value=digest_value_from_xml_path(getattr(note,"xml_path",None),root=ROOT)
        preview=document_preview.build_debit_note_preview(note,snapshot,digest_value=digest_value)
        return render_fiscal_document_pdf(preview)
    except Exception:  # noqa: BLE001 - fall back to minimal printable representation
        return None
def _pdf(note):
    if note.pdf_path:return
    rendered=_render_note_pdf(note)
    if rendered is not None:
        raw=rendered
    else:
        raw=(f"%PDF-1.4\n% NOTA DE DEBITO {note.series}-{note.number} TOTAL {note.total}\n%%EOF").encode()
    _save(note,"pdf",base64.b64encode(raw).decode())
def _apply(note,result):
    result=dict(result or {})
    previous=json.loads(note.response_json) if note.response_json else {}
    previous_accepted=fiscal_status.has_valid_accepted_evidence(previous,root=ROOT,cdr_path=note.cdr_path,cdr_hash=note.cdr_hash)
    outcome=fiscal_status.classify_result(result); note.attempt_count=(note.attempt_count or 0)+1
    if outcome==fiscal_status.UNCERTAIN and previous_accepted:
        note.response_json=canonical(fiscal_status.preserved_accepted_response(previous,result,reason="uncertain_consultation"))
        if note.transport_status!="DELIVERED": note.transport_status="RECONCILING"
        return
    if outcome==fiscal_status.REJECTED and previous_accepted:
        note.response_json=canonical(fiscal_status.preserved_accepted_response(previous,result,reason="conflicting_rejection_without_new_cdr")); return
    if outcome!=fiscal_status.UNCERTAIN: result={**previous,**result}
    note.response_json=canonical(result)
    if outcome==fiscal_status.UNCERTAIN:
        note.transport_status="TIMEOUT" if result.get("timeout") else "RECONCILING"; note.tax_status="UNKNOWN"; return
    note.cdr_code=result.get("cdr_code") or result.get("sunat_code") or None
    for kind,(key,_,_) in ARTIFACTS.items():
        if result.get(key): _save(note,kind,result[key])
    _pdf(note)
    if outcome==fiscal_status.ACCEPTED:
        if not note.xml_path or not note.cdr_path:
            result["artifact_error"]="SUNAT accepted the document but the adapter response omitted artifacts; repair without re-sending."
            note.response_json=canonical(result); note.transport_status="DELIVERED"; note.tax_status="UNKNOWN"; return
        note.transport_status="DELIVERED"; note.tax_status="ACCEPTED_WITH_OBSERVATIONS" if result.get("cdr_notes") else "ACCEPTED"; return
    note.transport_status="DELIVERED"; note.tax_status="REJECTED"
def _source_lines(db,emission):
    rows=list(db.scalars(select(FiscalEmissionItem).where(FiscalEmissionItem.emission_id==emission.id).order_by(FiscalEmissionItem.line_number)))
    if not rows: raise LookupError("Líneas fiscales originales no encontradas")
    return rows
def create(db:Session,*,tenant_id,idempotency_key,request):
    digest=hashlib.sha256(canonical(request).encode()).hexdigest(); existing=db.scalar(select(FiscalDebitNote).where(FiscalDebitNote.tenant_id==tenant_id,FiscalDebitNote.idempotency_key==idempotency_key))
    if existing:
        if existing.payload_hash!=digest: raise ConflictError("Idempotency-Key ya fue usada con otro payload")
        return existing
    emission=db.scalar(select(FiscalEmission).where(FiscalEmission.id==request["affected_document_id"],FiscalEmission.tenant_id==tenant_id).with_for_update())
    if not emission: raise LookupError("Documento afectado no encontrado")
    environment=configured_environment(db, tenant_id)
    if emission.document_type not in ADJUSTABLE_DOCUMENT_TYPES or emission.status not in ACCEPTED_SOURCE_STATUSES or (emission.environment or "").upper()!=environment: raise ValueError(f"La nota requiere una factura o boleta {environment} aceptada")
    _validate_affected_series(emission,request["series"])
    snapshot=json.loads(emission.request_payload or "null")
    if not snapshot: raise LookupError("Snapshot fiscal no encontrado")
    ruc=snapshot.get("issuer",{}).get("ruc"); currency=snapshot.get("document",{}).get("currency")
    if not ruc or not currency: raise LookupError("Snapshot fiscal incompleto")
    configured=db.scalar(select(ConfigDocumentSeries.id).where(ConfigDocumentSeries.tenant_id==tenant_id,ConfigDocumentSeries.document_type.in_(("NOTA_DEBITO","08")),ConfigDocumentSeries.series==request["series"],ConfigDocumentSeries.is_active.is_(True)))
    if configured is None: raise ValueError("Serie 08 activa no encontrada")
    certificate=db.scalar(select(ConfigSunatCertificate).where(ConfigSunatCertificate.tenant_id==tenant_id,ConfigSunatCertificate.ruc==ruc))
    if certificate is None: raise ValueError("Certificado SUNAT no configurado para el emisor")
    now=datetime.now(UTC); not_before=certificate.not_before if certificate.not_before.tzinfo else certificate.not_before.replace(tzinfo=UTC); not_after=certificate.not_after if certificate.not_after.tzinfo else certificate.not_after.replace(tzinfo=UTC)
    if not certificate.sol_user.strip() or not certificate.fingerprint_sha256.strip() or not_before>now or not_after<=now: raise ValueError("Certificado o credenciales SUNAT incompletas o fuera de vigencia")
    adapter_client.preflight()
    _description,mechanism=reason_rule(request["reason_code"]); sources=_source_lines(db,emission)
    source_map={x.id:x for x in sources}
    if request.get("lines"):
        effects=[]
        for requested in request["lines"]:
            source=source_map.get(requested["source_item_id"])
            if not source: raise ValueError("Línea fiscal no pertenece al comprobante")
            taxable,igv,total=split_gross(requested["amount"],source.tax_rate); effects.append((source,taxable,igv,total))
    else:
        allocated=distribute(request["amount"],[{"source":x,"total":x.total,"tax_rate":x.tax_rate} for x in sources])
        effects=[(x["source"],x["taxable"],x["igv"],x["total"]) for x in allocated]
    taxable=sum(x[1] for x in effects); igv=sum(x[2] for x in effects); total=sum(x[3] for x in effects)
    sequence=db.scalar(select(FiscalSequence).where(FiscalSequence.tenant_id==tenant_id,FiscalSequence.issuer_ruc==ruc,FiscalSequence.environment==environment,FiscalSequence.document_type=="08",FiscalSequence.series==request["series"]).with_for_update())
    if not sequence: sequence=FiscalSequence(tenant_id=tenant_id,issuer_ruc=ruc,environment=environment,document_type="08",series=request["series"],next_number=1); db.add(sequence); db.flush()
    number=sequence.next_number; sequence.next_number+=1
    payload={**snapshot,"environment":environment,"document":{**snapshot["document"],"type":"debit_note","serie":request["series"],"number":number,"issue_date":date.today().isoformat()},"reference":{"document_type":_affected_sunat_type(emission),"serie":emission.document_series,"number":emission.document_number,"reason_code":request["reason_code"],"reason":request["reason"],"catalog_version":CATALOG_VERSION,"mechanism":mechanism},"items":[{"description":s.description,"quantity":1,"unit_value":float(t),"subtotal":float(t),"igv":float(i),"tax_rate":float(s.tax_rate),"tax_affectation_code":s.tax_affectation_code,"total":float(a),"unit_code":s.unit_code or "NIU"} for s,t,i,a in effects],"totals":{"taxable":float(taxable),"igv":float(igv),"total":float(total)}}
    note=FiscalDebitNote(tenant_id=tenant_id,affected_emission_id=emission.id,environment=environment,issuer_ruc=ruc,series=request["series"],number=number,currency=currency,reason_code=request["reason_code"],reason=request["reason"],affected_document_type=_affected_sunat_type(emission),affected_series=emission.document_series,affected_number=emission.document_number,total=total,taxable=taxable,igv=igv,mechanism=mechanism,catalog_version=CATALOG_VERSION,snapshot_json=canonical(payload),payload_hash=digest,idempotency_key=idempotency_key,transport_status="SENDING")
    db.add(note); db.flush()
    for s,t,i,a in effects: db.add(FiscalDebitNoteItem(tenant_id=tenant_id,debit_note_id=note.id,emission_item_id=s.id,line_number=s.line_number,description=s.description,taxable=t,igv=i,total=a,tax_rate=s.tax_rate,tax_affectation_code=s.tax_affectation_code))
    try:_apply(note,adapter_client.emit_document(payload))
    except Exception as exc:  # noqa: BLE001 - transport outcomes are classified as UNKNOWN
        note.transport_status=note.tax_status="UNKNOWN"; note.response_json=canonical({"error":str(exc)}); note.attempt_count+=1
    if note.tax_status=="UNKNOWN":
        # Same transaction as the uncertain state; reconciliation never emits.
        fiscal_queue.enqueue_note_reconciliation(db,note=note,note_type="debit")
    _safe_enqueue_note_artifacts(db,note)
    db.flush(); return note
def get(db,tenant_id,note_id): return db.scalar(select(FiscalDebitNote).where(FiscalDebitNote.id==note_id,FiscalDebitNote.tenant_id==tenant_id))
def list_notes(db,tenant_id,affected_emission_id=None):
    statement=select(FiscalDebitNote).where(FiscalDebitNote.tenant_id==tenant_id)
    if affected_emission_id: statement=statement.where(FiscalDebitNote.affected_emission_id==affected_emission_id)
    return list(db.scalars(statement.order_by(FiscalDebitNote.created_at.desc())))
def context(db,tenant_id,emission_id):
    emission=db.scalar(select(FiscalEmission).where(FiscalEmission.id==emission_id,FiscalEmission.tenant_id==tenant_id))
    if not emission: raise LookupError("Documento afectado no encontrado")
    snapshot=json.loads(emission.request_payload or "null")
    if not snapshot: raise LookupError("Snapshot fiscal no encontrado")
    return {"affected_document_id":emission.id,"document_type":emission.document_type,"document_series":emission.document_series,"document_number":emission.document_number,"currency":snapshot["document"]["currency"],"totals":snapshot["totals"],"lines":[{"source_item_id":row.id,"line_number":row.line_number,"description":row.description,"total":row.total,"tax_rate":row.tax_rate,"tax_affectation_code":row.tax_affectation_code} for row in _source_lines(db,emission)]}
def reconcile(db,tenant_id,note_id):
    note=get(db,tenant_id,note_id)
    if not note: raise LookupError("Nota no encontrada")
    if note.tax_status!="UNKNOWN": raise ValueError("Solo una nota incierta puede conciliarse")
    _apply(note,adapter_client.reconcile_document(json.loads(note.snapshot_json)))
    _safe_enqueue_note_artifacts(db,note)
    db.flush(); return note
def repair(db,tenant_id,note_id):
    note=get(db,tenant_id,note_id)
    if not note: raise LookupError("Nota no encontrada")
    response=json.loads(note.response_json or "{}")
    if str(note.cdr_code or response.get("cdr_code"))!="0": raise ValueError("Sin evidencia de aceptación SUNAT")
    if not note.xml_path and response.get("xml_signed_hash"):
        signed=adapter_client.sign_document(json.loads(note.snapshot_json)); encoded=signed.get("xml_base64")
        if not encoded or signed.get("xml_signed_hash")!=response["xml_signed_hash"] or hashlib.sha256(base64.b64decode(encoded)).hexdigest()!=response["xml_signed_hash"]: raise ValueError("El XML reconstruido no coincide con el aceptado")
        _save(note,"xml",encoded)
    for kind,(key,_,_) in ARTIFACTS.items():
        if not getattr(note,f"{kind}_path") and response.get(key): _save(note,kind,response[key])
    _pdf(note)
    if not note.xml_path or not note.cdr_path: raise ValueError("No se pudieron reparar artefactos")
    note.transport_status="DELIVERED"; note.tax_status="ACCEPTED"
    _safe_enqueue_note_artifacts(db,note)
    db.flush(); return note
def _safe_enqueue_note_artifacts(db,note):
    try:
        artifact_archive.enqueue_note_artifacts(db,note,root=ROOT)
    except Exception as exc:  # noqa: BLE001 - outbox must never block notes
        artifact_archive._log("r2_archive_enqueue_failed",entity_id=getattr(note,"id",None),error_type=type(exc).__name__)
def artifact(note,kind):
    if not note or kind not in ARTIFACTS or not getattr(note,f"{kind}_path"): return None
    path=(ROOT/getattr(note,f"{kind}_path")).resolve()
    if ROOT.resolve() not in path.parents or not path.is_file(): return None
    return path.name,ARTIFACTS[kind][2],path.read_bytes()
