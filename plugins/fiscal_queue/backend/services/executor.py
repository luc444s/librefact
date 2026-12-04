from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.fiscal_queue.backend.models import FiscalJob
from plugins.fiscal_queue.backend.services import queue
from plugins.gre.backend.models import GreDocument
from plugins.gre.backend.services import documents as gre_documents
from plugins.ventas.facturacion.backend.credit_notes import service as credit_note_service
from plugins.ventas.facturacion.backend.debit_notes import service as debit_note_service
from plugins.ventas.facturacion.backend.models import FiscalCreditNote, FiscalDebitNote, FiscalEmission
from plugins.ventas.facturacion.backend.services import emissions as emission_service

OUTCOMES = ("completed", "retry", "manual_review", "cancelled")
FINAL_GRE_TAX_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED")
FINAL_NOTE_TAX_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED")
GRE_PROCESSING_DELAYS = (15, 30, 60, 120, 300, 600)


class LeaseError(RuntimeError):
    """The job is not RUNNING under the calling worker instance."""


@dataclass(frozen=True)
class ExecutionOutcome:
    job_id: str
    outcome: str
    reason_code: str | None = None
    retry_after_seconds: int | None = None

    def __post_init__(self) -> None:
        if self.outcome not in OUTCOMES:
            raise ValueError(f"Outcome fiscal no soportado: {self.outcome}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "outcome": self.outcome,
            "reason_code": self.reason_code,
            "retry_after_seconds": self.retry_after_seconds,
        }


def _now() -> datetime:
    return datetime.now(UTC)


def _validate_lease(job: FiscalJob, instance_id: str) -> None:
    if job.status != "RUNNING":
        raise LeaseError("El trabajo fiscal no está RUNNING.")
    if job.locked_by != instance_id:
        raise LeaseError("La instancia no es propietaria del lease.")
    if job.locked_until is None or job.locked_until <= _now():
        raise LeaseError("El lease del trabajo fiscal venció.")


def _gre_processing_delay(attempt: int) -> int:
    index = min(max(attempt - 1, 0), len(GRE_PROCESSING_DELAYS) - 1)
    return GRE_PROCESSING_DELAYS[index]


def _payload(job: FiscalJob) -> dict:
    value = job.payload_json
    return value if isinstance(value, dict) else {}


def _outcome(
    job: FiscalJob,
    outcome: str,
    reason_code: str | None = None,
    retry_after_seconds: int | None = None,
) -> ExecutionOutcome:
    return ExecutionOutcome(
        job_id=job.id,
        outcome=outcome,
        reason_code=reason_code,
        retry_after_seconds=retry_after_seconds,
    )


def _execute_gre(db: Session, job: FiscalJob) -> ExecutionOutcome:
    payload = _payload(job)
    document_id = str(payload.get("document_id") or job.entity_id)
    document = db.scalar(
        select(GreDocument)
        .where(
            GreDocument.id == document_id,
            GreDocument.tenant_id == job.tenant_id,
        )
        .with_for_update()
    )
    if document is None:
        return _outcome(job, "manual_review", "DOCUMENT_NOT_FOUND")

    expected_ticket = str(payload.get("expected_ticket") or "")
    expected_hash = str(payload.get("expected_payload_hash") or "")
    if (
        document.tenant_id != job.tenant_id
        or document.environment != job.environment
        or document.issuer_ruc != job.issuer_ruc
        or not expected_ticket
        or document.ticket != expected_ticket
        or not expected_hash
        or document.payload_hash != expected_hash
    ):
        return _outcome(job, "manual_review", "GRE_IDENTITY_MISMATCH")
    if not document.ticket:
        return _outcome(job, "manual_review", "TICKET_NOT_AVAILABLE")
    if document.tax_status in FINAL_GRE_TAX_STATUSES:
        return _outcome(job, "completed", "ALREADY_FINAL")

    gre_documents.reconcile_document(
        db, tenant_id=job.tenant_id, document_id=document.id
    )

    if document.tax_status in FINAL_GRE_TAX_STATUSES:
        if document.tax_status == "REJECTED":
            return _outcome(job, "completed", "SUNAT_REJECTED")
        if document.tax_status == "ACCEPTED_WITH_OBSERVATIONS":
            return _outcome(job, "completed", "SUNAT_ACCEPTED_WITH_OBSERVATIONS")
        return _outcome(job, "completed", "SUNAT_ACCEPTED")

    response = _json_object(document.response_json)
    code = str(response.get("code") or "")
    if code == "98":
        return _outcome(
            job,
            "retry",
            "SUNAT_PROCESSING",
            _gre_processing_delay(job.attempt_count),
        )
    if response.get("timeout") is True or response.get("transport_error"):
        return _outcome(job, "retry", "GRE_TRANSIENT_FAILURE")
    if document.tax_status == "UNKNOWN":
        return _outcome(job, "retry", "GRE_UNKNOWN_STATUS")
    return _outcome(job, "retry", "GRE_NOT_FINAL")


def _json_object(value: str | None) -> dict:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _execute_credit_note(db: Session, job: FiscalJob) -> ExecutionOutcome:
    return _execute_note(
        db,
        job,
        model=FiscalCreditNote,
        service=credit_note_service,
        reason_prefix="CREDIT_NOTE",
    )


def _execute_debit_note(db: Session, job: FiscalJob) -> ExecutionOutcome:
    return _execute_note(
        db,
        job,
        model=FiscalDebitNote,
        service=debit_note_service,
        reason_prefix="DEBIT_NOTE",
    )


def _execute_note(
    db: Session,
    job: FiscalJob,
    *,
    model: Any,
    service: Any,
    reason_prefix: str,
) -> ExecutionOutcome:
    payload = _payload(job)
    note_id = str(payload.get("note_id") or job.entity_id)
    note = db.scalar(
        select(model)
        .where(model.id == note_id, model.tenant_id == job.tenant_id)
        .with_for_update()
    )
    if note is None:
        return _outcome(job, "manual_review", f"{reason_prefix}_NOT_FOUND")

    expected_hash = str(payload.get("expected_payload_hash") or "")
    if (
        note.tenant_id != job.tenant_id
        or note.environment != job.environment
        or note.issuer_ruc != job.issuer_ruc
        or not expected_hash
        or note.payload_hash != expected_hash
    ):
        return _outcome(job, "manual_review", f"{reason_prefix}_IDENTITY_MISMATCH")
    if note.tax_status in FINAL_NOTE_TAX_STATUSES:
        return _outcome(job, "completed", "ALREADY_FINAL")
    if note.tax_status != "UNKNOWN":
        return _outcome(job, "manual_review", f"{reason_prefix}_UNEXPECTED_STATUS")

    service.reconcile(db, job.tenant_id, note.id)

    if note.tax_status in FINAL_NOTE_TAX_STATUSES:
        if note.tax_status == "REJECTED":
            return _outcome(job, "completed", f"{reason_prefix}_REJECTED")
        if note.tax_status == "ACCEPTED_WITH_OBSERVATIONS":
            return _outcome(
                job, "completed", f"{reason_prefix}_ACCEPTED_WITH_OBSERVATIONS"
            )
        return _outcome(job, "completed", f"{reason_prefix}_ACCEPTED")
    if note.tax_status == "UNKNOWN":
        return _outcome(job, "retry", f"{reason_prefix}_UNCERTAIN")
    return _outcome(job, "retry", f"{reason_prefix}_NOT_FINAL")


def execute(db: Session, *, job: FiscalJob, instance_id: str) -> ExecutionOutcome:
    """Apply one idempotent fiscal transition for a claimed job.

    This function never emits a document. It only consults SUNAT through the
    existing GRE or note reconciliation services.
    """
    _validate_lease(job, instance_id)
    try:
        if job.job_type == queue.GRE_TICKET_JOB:
            return _execute_gre(db, job)
        if job.job_type == queue.ANNULMENT_TICKET_JOB:
            return _execute_annulment(db, job)
        if job.job_type == queue.CREDIT_NOTE_JOB:
            return _execute_credit_note(db, job)
        if job.job_type == queue.DEBIT_NOTE_JOB:
            return _execute_debit_note(db, job)
        if job.job_type in (queue.INVOICE_JOB, queue.RECEIPT_JOB):
            return _execute_emission(db, job)
        if job.job_type == queue.EXTERNAL_DOCUMENT_JOB:
            return _execute_external_document(db, job)
        return _outcome(job, "manual_review", "UNSUPPORTED_JOB_TYPE")
    except LeaseError:
        raise
    except (LookupError, ValueError):
        return _outcome(job, "manual_review", "DOMAIN_INCONSISTENCY")
    except Exception:  # noqa: BLE001 - transient failure must only reschedule
        return _outcome(job, "retry", "TRANSIENT_EXECUTION_FAILURE")


def _execute_annulment(db: Session, job: FiscalJob) -> ExecutionOutcome:
    from plugins.fiscal_annulments.backend.models import FiscalAnnulment
    from plugins.fiscal_annulments.backend.services import annulments as service

    payload = _payload(job)
    item = db.scalar(select(FiscalAnnulment).where(FiscalAnnulment.id == str(payload.get("annulment_id") or job.entity_id),
        FiscalAnnulment.tenant_id == job.tenant_id).with_for_update())
    if item is None: return _outcome(job, "manual_review", "ANNULMENT_NOT_FOUND")
    if (item.environment != job.environment or item.issuer_ruc != job.issuer_ruc or
        item.ticket != payload.get("expected_ticket") or item.xml_hash != payload.get("expected_xml_hash")):
        return _outcome(job, "manual_review", "ANNULMENT_IDENTITY_MISMATCH")
    if item.tax_status in FINAL_GRE_TAX_STATUSES: return _outcome(job, "completed", "ALREADY_FINAL")
    # Consultation is injected through the domain seam in deployments/tests;
    # importantly this executor never calls send or regenerates XML.
    consultant = getattr(service, "consult_ticket", None)
    if consultant is None: return _outcome(job, "retry", "ANNULMENT_CONSULTATION_UNAVAILABLE", _gre_processing_delay(job.attempt_count))
    result = consultant(item)
    service.apply_cdr(item, result)
    from plugins.fiscal_annulments.backend.services import events

    events.notify_change(
        db,
        tenant_id=item.tenant_id,
        annulment_id=item.id,
        tax_status=item.tax_status,
        transport_status=item.transport_status,
    )
    if item.tax_status in FINAL_GRE_TAX_STATUSES: return _outcome(job, "completed", "SUNAT_" + item.tax_status)
    return _outcome(job, "retry", "SUNAT_PROCESSING", _gre_processing_delay(job.attempt_count))


def _execute_emission(db: Session, job: FiscalJob) -> ExecutionOutcome:
    import hashlib

    payload = _payload(job)
    emission_id = str(payload.get("emission_id") or job.entity_id)
    emission = db.scalar(select(FiscalEmission).where(FiscalEmission.id == emission_id, FiscalEmission.tenant_id == job.tenant_id).with_for_update())
    if emission is None:
        return _outcome(job, "manual_review", "EMISSION_NOT_FOUND")
    expected_type = "FACTURA" if job.job_type == queue.INVOICE_JOB else "BOLETA"
    actual_hash = hashlib.sha256((emission.request_payload or "").encode()).hexdigest()
    if (emission.document_type != expected_type or emission.environment != job.environment
            or str(emission.document_series) != str(payload.get("series"))
            or int(emission.document_number) != int(payload.get("number", -1))
            or payload.get("issuer_ruc") != job.issuer_ruc
            or payload.get("environment") != job.environment
            or payload.get("expected_request_hash") != actual_hash):
        return _outcome(job, "manual_review", "EMISSION_IDENTITY_MISMATCH")
    if emission.status in ("ACCEPTED", "REJECTED"):
        return _outcome(job, "completed", "ALREADY_FINAL")
    if emission.status != "UNKNOWN":
        return _outcome(job, "manual_review", "EMISSION_UNEXPECTED_STATUS")
    emission_service.reconcile_emission(db, tenant_id=job.tenant_id, emission_id=emission.id)
    if emission.status == "ACCEPTED":
        return _outcome(job, "completed", "SUNAT_ACCEPTED")
    if emission.status == "REJECTED":
        return _outcome(job, "completed", "SUNAT_REJECTED")
    return _outcome(job, "retry", "SUNAT_INCONCLUSIVE")


def _execute_external_document(db: Session, job: FiscalJob) -> ExecutionOutcome:
    from plugins.nubefact_compat.backend.models import NubefactRequest
    from plugins.nubefact_compat.backend.services import adapter_client, orchestrator
    payload = _payload(job)
    record = db.scalar(select(NubefactRequest).where(NubefactRequest.id == str(payload.get("request_id") or job.entity_id),
        NubefactRequest.tenant_id == job.tenant_id).with_for_update())
    if record is None: return _outcome(job, "manual_review", "EXTERNAL_DOCUMENT_NOT_FOUND")
    if (record.environment != job.environment or record.issuer_ruc != job.issuer_ruc
            or record.payload_hash != payload.get("expected_payload_hash")
            or record.sunat_type != payload.get("sunat_type") or record.series != payload.get("series")
            or record.number != int(payload.get("number", -1))):
        return _outcome(job, "manual_review", "EXTERNAL_DOCUMENT_IDENTITY_MISMATCH")
    if record.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
        return _outcome(job, "completed", "ALREADY_FINAL")
    if record.tax_status != "UNKNOWN" or not record.adapter_payload_json:
        return _outcome(job, "manual_review", "EXTERNAL_DOCUMENT_UNEXPECTED_STATUS")
    # status() is the consultation endpoint. emit() is deliberately unreachable here.
    result = adapter_client.status(json.loads(record.adapter_payload_json))
    data = json.loads(record.payload_json)
    orchestrator._apply(record, data, result)
    if record.tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"):
        return _outcome(job, "completed", "SUNAT_" + record.tax_status)
    return _outcome(job, "retry", "SUNAT_INCONCLUSIVE")
