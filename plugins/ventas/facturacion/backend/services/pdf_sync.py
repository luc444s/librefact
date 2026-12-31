"""Generate missing historical emission PDFs and enqueue them for R2."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import artifact_archive

logger = logging.getLogger(__name__)

FINAL_EMISSION_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED")


def _valid_pdf(emission: FiscalEmission, root: Path) -> bool:
    if not emission.pdf_path or not emission.pdf_hash:
        return False
    candidate = (root / emission.pdf_path).resolve()
    storage_root = (root / "storage" / "sunat" / "pdf").resolve()
    if storage_root not in candidate.parents or not candidate.is_file():
        return False
    digest, _ = artifact_archive.hash_file(candidate)
    return digest == emission.pdf_hash


def sync_tenant_pdfs(db: Session, *, tenant_id: str, root: Path | None = None) -> dict:
    """Create missing PDFs for final emissions of one tenant and queue them.

    Idempotent: existing valid PDFs and already-queued/archived rows with the
    same hash are left untouched.
    """
    from plugins.ventas.facturacion.backend.services import (
        emissions as emission_service,
    )

    project_root = (root or artifact_archive.PROJECT_ROOT).resolve()
    emissions = db.scalars(
        select(FiscalEmission).where(
            FiscalEmission.tenant_id == tenant_id,
            FiscalEmission.status.in_(FINAL_EMISSION_STATUSES),
        )
    ).all()
    summary = {"scanned": 0, "generated": 0, "queued": 0, "skipped": 0}
    for emission in emissions:
        summary["scanned"] += 1
        raw_payload = emission.request_payload
        if not raw_payload:
            summary["skipped"] += 1
            continue
        try:
            payload = json.loads(raw_payload)
        except (TypeError, ValueError):
            summary["skipped"] += 1
            continue
        if not isinstance(payload, dict):
            summary["skipped"] += 1
            continue

        had_valid_pdf = _valid_pdf(emission, project_root)
        previous_hash = emission.pdf_hash
        try:
            emission_service._ensure_emission_pdf(emission, payload, force=True)
        except Exception as exc:  # noqa: BLE001 - one bad payload must not stop batch
            artifact_archive._log(
                "r2_pdf_sync_generation_failed",
                tenant_id=tenant_id,
                emission_id=emission.id,
                error_type=type(exc).__name__,
            )
            summary["skipped"] += 1
            continue

        if not _valid_pdf(emission, project_root):
            summary["skipped"] += 1
            continue
        if not had_valid_pdf or previous_hash != emission.pdf_hash:
            summary["generated"] += 1

        context = artifact_archive._entity_context(emission)
        if context is None:
            summary["skipped"] += 1
            continue
        existing = artifact_archive._existing(db, context, "PDF")
        before_hash = existing.source_hash if existing is not None else None
        size = artifact_archive._file_size(emission.pdf_path, project_root)
        if size is None:
            summary["skipped"] += 1
            continue
        try:
            row = artifact_archive.enqueue(
                db,
                emission,
                "PDF",
                emission.pdf_path,
                emission.pdf_hash,
                size,
            )
        except Exception as exc:  # noqa: BLE001 - outbox error must not stop batch
            artifact_archive._log(
                "r2_pdf_sync_enqueue_failed",
                tenant_id=tenant_id,
                emission_id=emission.id,
                error_type=type(exc).__name__,
            )
            summary["skipped"] += 1
            continue
        if row is not None and (existing is None or before_hash != emission.pdf_hash):
            summary["queued"] += 1
    logger.info(
        json.dumps(
            {
                "event": "r2_pdf_sync_completed",
                "tenant_id": tenant_id,
                **summary,
            },
            sort_keys=True,
        )
    )
    return summary
