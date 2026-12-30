"""Hard deletion of BETA fiscal artifacts.

Beta documents have no fiscal validity and are used only for testing.  Purging
them frees the local ``(tenant, series, number)`` identity so the same
correlative can be emitted again, for example after switching to PRODUCTION.
Production documents must never be removed by this module.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from plugins.ventas.backend.models import SalesOrder, SalesOrderEvent, SalesOrderItem
from plugins.ventas.facturacion.backend.models import (
    FiscalArtifactArchive,
    FiscalCreditNote,
    FiscalCreditNoteItem,
    FiscalDebitNote,
    FiscalDebitNoteItem,
    FiscalEmission,
    FiscalEmissionItem,
)

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_STORAGE_ROOT = _PROJECT_ROOT / "storage" / "sunat"


class EmissionPurgeError(ValueError):
    pass


def _has_table(db: Session, name: str) -> bool:
    """Check an optional plugin table on the session's own connection."""
    try:
        connection = db.connection()
        return connection.dialect.has_table(connection, name)
    except Exception:  # noqa: BLE001 - legacy/unit sessions may not expose a bind
        return False


def _remove_stored_file(relative_path: str | None) -> None:
    if not relative_path:
        return
    path = (_PROJECT_ROOT / relative_path).resolve()
    root = _STORAGE_ROOT.resolve()
    if root not in path.parents or not path.is_file():
        return
    path.unlink(missing_ok=True)


def _remove_note_files(note) -> None:
    for name in ("xml_path", "pdf_path", "cdr_path"):
        _remove_stored_file(getattr(note, name, None))


def _require_beta(value: str | None, label: str) -> None:
    if str(value or "").upper() != "BETA":
        raise EmissionPurgeError(
            f"Solo se pueden eliminar definitivamente {label} del entorno BETA"
        )


def _delete_archives(db: Session, *, entity_type: str, entity_ids: list[str]) -> None:
    if not entity_ids or not _has_table(db, "fiscal_artifact_archives"):
        return
    db.execute(
        delete(FiscalArtifactArchive).where(
            FiscalArtifactArchive.entity_type == entity_type,
            FiscalArtifactArchive.entity_id.in_(entity_ids),
        )
    )


def _delete_jobs(db: Session, *, entity_type: str, entity_ids: list[str]) -> None:
    if not entity_ids or not _has_table(db, "fiscal_jobs"):
        return
    from plugins.fiscal_queue.backend.models import FiscalJob

    db.execute(
        delete(FiscalJob).where(
            FiscalJob.entity_type == entity_type,
            FiscalJob.entity_id.in_(entity_ids),
        )
    )


def _delete_credit_notes(db: Session, *, tenant_id: str, emission_id: str) -> None:
    notes = list(
        db.scalars(
            select(FiscalCreditNote).where(
                FiscalCreditNote.tenant_id == tenant_id,
                FiscalCreditNote.affected_emission_id == emission_id,
            )
        )
    )
    for note in notes:
        _require_beta(note.environment, "notas de crédito")
    if not notes:
        return
    note_ids = [note.id for note in notes]
    db.execute(
        delete(FiscalCreditNoteItem).where(
            FiscalCreditNoteItem.credit_note_id.in_(note_ids)
        )
    )
    _delete_jobs(db, entity_type="CREDIT_NOTE", entity_ids=note_ids)
    _delete_archives(db, entity_type="CREDIT_NOTE", entity_ids=note_ids)
    for note in notes:
        _remove_note_files(note)
    db.execute(delete(FiscalCreditNote).where(FiscalCreditNote.id.in_(note_ids)))


def _delete_debit_notes(db: Session, *, tenant_id: str, emission_id: str) -> None:
    notes = list(
        db.scalars(
            select(FiscalDebitNote).where(
                FiscalDebitNote.tenant_id == tenant_id,
                FiscalDebitNote.affected_emission_id == emission_id,
            )
        )
    )
    for note in notes:
        _require_beta(note.environment, "notas de débito")
    if not notes:
        return
    note_ids = [note.id for note in notes]
    db.execute(
        delete(FiscalDebitNoteItem).where(
            FiscalDebitNoteItem.debit_note_id.in_(note_ids)
        )
    )
    _delete_jobs(db, entity_type="DEBIT_NOTE", entity_ids=note_ids)
    _delete_archives(db, entity_type="DEBIT_NOTE", entity_ids=note_ids)
    for note in notes:
        _remove_note_files(note)
    db.execute(delete(FiscalDebitNote).where(FiscalDebitNote.id.in_(note_ids)))


def _delete_annulments(db: Session, *, tenant_id: str, emission_id: str) -> None:
    if not _has_table(db, "fiscal_annulments"):
        return
    from plugins.fiscal_annulments.backend.models import FiscalAnnulment

    annulments = list(
        db.scalars(
            select(FiscalAnnulment).where(
                FiscalAnnulment.tenant_id == tenant_id,
                FiscalAnnulment.original_document_id == emission_id,
            )
        )
    )
    for annulment in annulments:
        _require_beta(annulment.environment, "anulaciones")
    if not annulments:
        return
    annulment_ids = [annulment.id for annulment in annulments]
    _delete_jobs(db, entity_type="FISCAL_ANNULMENT", entity_ids=annulment_ids)
    db.execute(delete(FiscalAnnulment).where(FiscalAnnulment.id.in_(annulment_ids)))


def _delete_external_identity(db: Session, *, tenant_id: str, emission: FiscalEmission) -> None:
    if not _has_table(db, "nubefact_external_identities"):
        return
    from plugins.nubefact_compat.backend.models import (
        NubefactExternalIdentity,
        NubefactIntegration,
    )

    integration = db.scalar(
        select(NubefactIntegration).where(NubefactIntegration.tenant_id == tenant_id)
    )
    if integration is None:
        return
    db.execute(
        delete(NubefactExternalIdentity).where(
            NubefactExternalIdentity.integration_id == integration.id,
            NubefactExternalIdentity.environment == "BETA",
            NubefactExternalIdentity.canonical_series == emission.document_series,
            NubefactExternalIdentity.canonical_number == emission.document_number,
        )
    )


def _delete_order_if_empty(
    db: Session, *, tenant_id: str, order_id: str
) -> bool:
    """Remove the originating order once it has no fiscal emissions left."""
    remaining = db.scalar(
        select(func.count())
        .select_from(FiscalEmission)
        .where(FiscalEmission.order_id == order_id)
    )
    if remaining:
        return False
    exists = db.scalar(
        select(func.count())
        .select_from(SalesOrder)
        .where(SalesOrder.id == order_id, SalesOrder.tenant_id == tenant_id)
    )
    if not exists:
        return False
    db.execute(delete(SalesOrderItem).where(SalesOrderItem.order_id == order_id))
    db.execute(delete(SalesOrderEvent).where(SalesOrderEvent.order_id == order_id))
    db.execute(
        delete(SalesOrder).where(
            SalesOrder.id == order_id,
            SalesOrder.tenant_id == tenant_id,
        )
    )
    db.flush()
    return True


def _purge_locked_emission(db: Session, *, tenant_id: str, emission: FiscalEmission) -> dict:
    _require_beta(emission.environment, "comprobantes")
    if str(emission.status or "").upper() == "SENDING":
        raise EmissionPurgeError(
            "No se puede eliminar una emisión BETA mientras está en envío"
        )
    _delete_credit_notes(db, tenant_id=tenant_id, emission_id=emission.id)
    _delete_debit_notes(db, tenant_id=tenant_id, emission_id=emission.id)
    _delete_annulments(db, tenant_id=tenant_id, emission_id=emission.id)
    _delete_external_identity(db, tenant_id=tenant_id, emission=emission)
    db.execute(
        delete(FiscalEmissionItem).where(FiscalEmissionItem.emission_id == emission.id)
    )
    _delete_jobs(db, entity_type="FISCAL_EMISSION", entity_ids=[emission.id])
    _delete_archives(db, entity_type="FISCAL_EMISSION", entity_ids=[emission.id])

    summary = {
        "emission_id": emission.id,
        "document_type": emission.document_type,
        "document_series": emission.document_series,
        "document_number": emission.document_number,
        "environment": emission.environment,
    }
    _remove_stored_file(emission.xml_path)
    _remove_stored_file(emission.cdr_zip_path)
    _remove_stored_file(getattr(emission, "pdf_path", None))
    db.delete(emission)
    db.flush()
    return summary


def purge_beta_emission(db: Session, *, tenant_id: str, emission_id: str) -> dict:
    """Permanently remove one BETA emission and every local dependent artifact.

    Returns a summary for auditing.  Raises ``LookupError`` when the emission
    does not belong to the tenant and ``EmissionPurgeError`` for guard failures.
    """
    emission = db.scalar(
        select(FiscalEmission)
        .where(
            FiscalEmission.id == emission_id,
            FiscalEmission.tenant_id == tenant_id,
        )
        .with_for_update()
    )
    if emission is None:
        raise LookupError("Emisión no encontrada")

    order_id = emission.order_id
    summary = _purge_locked_emission(db, tenant_id=tenant_id, emission=emission)
    order_deleted = _delete_order_if_empty(db, tenant_id=tenant_id, order_id=order_id)
    return {**summary, "order_deleted": order_deleted}


def purge_beta_order(db: Session, *, tenant_id: str, order_id: str) -> dict:
    """Remove a sales order and all of its BETA emissions and artifacts.

    The whole purge is refused when the order has any non-BETA emission.
    """
    order = db.execute(
        select(SalesOrder.document_type, SalesOrder.document_full_number, SalesOrder.status)
        .where(SalesOrder.id == order_id, SalesOrder.tenant_id == tenant_id)
        .with_for_update()
    ).first()
    if order is None:
        raise LookupError("Pedido no encontrado")

    emissions = list(
        db.scalars(
            select(FiscalEmission)
            .where(
                FiscalEmission.order_id == order_id,
                FiscalEmission.tenant_id == tenant_id,
            )
            .with_for_update()
        )
    )
    for emission in emissions:
        _require_beta(emission.environment, "pedidos")
    if not emissions and str(order.status or "").upper() not in ("CANCELLED", "CLOSED"):
        raise EmissionPurgeError(
            "El pedido no tiene comprobantes BETA; cancélalo o ciérralo antes de eliminarlo"
        )

    purged = [
        _purge_locked_emission(db, tenant_id=tenant_id, emission=emission)
        for emission in emissions
    ]
    db.execute(delete(SalesOrderItem).where(SalesOrderItem.order_id == order_id))
    db.execute(delete(SalesOrderEvent).where(SalesOrderEvent.order_id == order_id))
    db.execute(
        delete(SalesOrder).where(
            SalesOrder.id == order_id,
            SalesOrder.tenant_id == tenant_id,
        )
    )
    db.flush()
    return {
        "order_id": order_id,
        "emissions_purged": len(purged),
        "document_type": order.document_type,
        "document_full_number": order.document_full_number,
        "order_deleted": True,
    }
