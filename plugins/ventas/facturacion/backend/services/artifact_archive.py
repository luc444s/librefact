"""Minimal Python outbox integration for the Rust R2 archiver.

Python never talks to Cloudflare R2, never handles R2 credentials and never
extracts the CDR ZIP.  It only records local artifacts in
``fiscal_artifact_archives`` when the global archive flag is enabled and builds
public object URLs for archived emission artifacts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import (
    FiscalArtifactArchive,
    FiscalCreditNote,
    FiscalDebitNote,
    FiscalEmission,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[5]

TRUTHY = {"1", "true", "yes", "on"}
FALSY = {"0", "false", "no", "off"}
ARTIFACT_KINDS = ("PDF", "XML", "CDR")
PUBLIC_LINK_KEYS = ("pdf", "xml", "cdr")
_ARTIFACT_TO_LINK = {"PDF": "pdf", "XML": "xml", "CDR": "cdr"}


def _log(event: str, **fields) -> None:
    payload = {"event": event, **fields}
    logger.info(json.dumps(payload, sort_keys=True, default=str))


def archive_enabled() -> bool:
    raw = os.environ.get("LIBREFACT_R2_ARCHIVE_ENABLED")
    if raw is None:
        return False
    value = raw.strip().lower()
    if value in TRUTHY:
        return True
    if value in FALSY:
        return False
    _log("r2_archive_flag_invalid")
    return False


def public_base_url() -> str | None:
    raw = (os.environ.get("LIBREFACT_R2_PUBLIC_BASE_URL") or "").strip()
    if not raw:
        return None
    if not raw.lower().startswith("https://"):
        _log("r2_public_base_url_invalid_scheme")
        return None
    base = raw.rstrip("/")
    if len(base) <= len("https://"):
        return None
    return base


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _resolve_local(relative_path: str, root: Path | None = None) -> Path | None:
    if not relative_path:
        return None
    base = (root or PROJECT_ROOT).resolve()
    storage = (base / "storage" / "sunat").resolve()
    candidate = (base / relative_path).resolve()
    if storage not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def _file_size(relative_path: str, root: Path | None = None) -> int | None:
    candidate = _resolve_local(relative_path, root)
    if candidate is None:
        return None
    return candidate.stat().st_size


def _is_emission(entity) -> bool:
    if isinstance(entity, FiscalEmission) or type(entity).__name__ == "FiscalEmission":
        return True
    return hasattr(entity, "document_series") and hasattr(entity, "request_payload") and not hasattr(entity, "series")


def _note_type(entity) -> str | None:
    if isinstance(entity, FiscalCreditNote) or type(entity).__name__ == "FiscalCreditNote":
        return "CREDIT_NOTE"
    if isinstance(entity, FiscalDebitNote) or type(entity).__name__ == "FiscalDebitNote":
        return "DEBIT_NOTE"
    if hasattr(entity, "series") and hasattr(entity, "issuer_ruc"):
        doc_type = str(getattr(entity, "document_type", "") or "").strip()
        name = type(entity).__name__.lower()
        if doc_type == "07" or "credit" in name:
            return "CREDIT_NOTE"
        if doc_type == "08" or "debit" in name:
            return "DEBIT_NOTE"
    return None


def _entity_context(entity) -> dict | None:
    """Derive immutable fiscal identity from the entity or its snapshot."""
    if _is_emission(entity):
        environment = str(getattr(entity, "environment", "") or "").upper()
        try:
            snapshot = json.loads(getattr(entity, "request_payload", "") or "{}")
        except (TypeError, ValueError):
            snapshot = {}
        if not isinstance(snapshot, dict):
            snapshot = {}
        document = snapshot.get("document") if isinstance(snapshot.get("document"), dict) else {}
        issuer = snapshot.get("issuer") if isinstance(snapshot.get("issuer"), dict) else {}
        ruc = str(issuer.get("ruc") or "").strip()
        series = str(getattr(entity, "document_series", "") or document.get("serie") or "").strip()
        number = getattr(entity, "document_number", None)
        if number in (None, "") and document.get("number") is not None:
            number = document.get("number")
        try:
            number = int(number)
        except (TypeError, ValueError):
            return None
        document_type = (
            "03"
            if str(getattr(entity, "document_type", "") or document.get("type") or "").upper()
            in ("BOLETA", "03")
            else "01"
        )
        if not ruc or not series or environment not in ("BETA", "PRODUCTION"):
            return None
        return {
            "entity_type": "FISCAL_EMISSION",
            "entity_id": getattr(entity, "id", None),
            "tenant_id": getattr(entity, "tenant_id", None),
            "environment": environment,
            "issuer_ruc": ruc,
            "document_type": document_type,
            "series": series,
            "number": number,
        }

    note_type = _note_type(entity)
    if note_type is not None:
        is_credit = note_type == "CREDIT_NOTE"
        entity_type = note_type
        default_doc = "07" if is_credit else "08"
        environment = str(getattr(entity, "environment", "") or "").upper()
        ruc = str(getattr(entity, "issuer_ruc", "") or "").strip()
        series = str(getattr(entity, "series", "") or "").strip()
        document_type = str(getattr(entity, "document_type", "") or default_doc).strip()
        try:
            number = int(getattr(entity, "number", 0))
        except (TypeError, ValueError):
            return None
        if (
            not ruc
            or not series
            or not getattr(entity, "id", None)
            or not getattr(entity, "tenant_id", None)
            or environment not in ("BETA", "PRODUCTION")
            or document_type not in ("07", "08")
        ):
            return None
        return {
            "entity_type": entity_type,
            "entity_id": entity.id,
            "tenant_id": entity.tenant_id,
            "environment": environment,
            "issuer_ruc": ruc,
            "document_type": document_type,
            "series": series,
            "number": number,
        }
    return None


def _existing(db: Session, context: dict, kind: str) -> FiscalArtifactArchive | None:
    return db.scalar(
        select(FiscalArtifactArchive).where(
            FiscalArtifactArchive.tenant_id == context["tenant_id"],
            FiscalArtifactArchive.entity_type == context["entity_type"],
            FiscalArtifactArchive.entity_id == context["entity_id"],
            FiscalArtifactArchive.artifact_kind == kind,
        )
    )


def enqueue(db: Session, entity, kind: str, path: str, hash: str, size: int):
    """Insert or update one outbox row; no-op when the archive flag is off."""
    if not archive_enabled():
        return None
    kind = str(kind or "").upper()
    if kind not in ARTIFACT_KINDS:
        raise ValueError(f"Tipo de artefacto inválido: {kind}")
    context = _entity_context(entity)
    if context is None:
        raise ValueError("Entidad fiscal sin identidad suficiente para archivar")
    if not context["entity_id"] or not context["tenant_id"]:
        raise ValueError("Entidad fiscal sin id/tenant para archivar")
    source_hash = str(hash or "").strip().lower()
    if not source_hash or len(source_hash) != 64:
        raise ValueError("Hash de artefacto inválido")
    source_path = str(path or "").strip()
    if not source_path:
        raise ValueError("Ruta de artefacto inválida")
    source_size = int(size)
    if source_size < 0:
        raise ValueError("Tamaño de artefacto inválido")

    existing = _existing(db, context, kind)
    if existing is not None:
        if existing.source_hash == source_hash:
            return existing
        existing.source_path = source_path
        existing.source_hash = source_hash
        existing.source_size = source_size
        existing.environment = context["environment"]
        existing.issuer_ruc = context["issuer_ruc"]
        existing.document_type = context["document_type"]
        existing.series = context["series"]
        existing.number = context["number"]
        existing.status = "PENDING"
        existing.attempt_count = 0
        existing.available_at = _utc_now()
        existing.locked_by = None
        existing.locked_until = None
        existing.bucket = None
        existing.object_key = None
        existing.etag = None
        existing.archived_size = None
        existing.archived_at = None
        existing.last_error_code = None
        existing.last_error_message = None
        existing.updated_at = _utc_now()
        db.flush()
        return existing

    row = FiscalArtifactArchive(
        tenant_id=context["tenant_id"],
        entity_type=context["entity_type"],
        entity_id=context["entity_id"],
        environment=context["environment"],
        issuer_ruc=context["issuer_ruc"],
        document_type=context["document_type"],
        series=context["series"],
        number=context["number"],
        artifact_kind=kind,
        source_path=source_path,
        source_hash=source_hash,
        source_size=source_size,
        status="PENDING",
        attempt_count=0,
        available_at=_utc_now(),
    )
    db.add(row)
    db.flush()
    return row


def _enqueue_isolated(db: Session, entity, kind: str, path: str, hash: str, size: int):
    """Never let an outbox failure roll back or block fiscal persistence."""
    begin_nested = getattr(db, "begin_nested", None)
    try:
        if callable(begin_nested):
            with begin_nested():
                return enqueue(db, entity, kind, path, hash, size)
        return enqueue(db, entity, kind, path, hash, size)
    except Exception as exc:  # noqa: BLE001 - archiving must never block emission
        _log(
            "r2_archive_enqueue_failed",
            entity_type=type(entity).__name__,
            artifact_kind=kind,
            error_type=type(exc).__name__,
        )
        return None


def enqueue_emission_artifacts(db: Session, emission, *, root: Path | None = None) -> int:
    if not archive_enabled():
        return 0
    if not getattr(emission, "id", None) or not getattr(emission, "tenant_id", None):
        return 0
    candidates = (
        ("XML", getattr(emission, "xml_path", None), getattr(emission, "xml_signed_hash", None)),
        ("CDR", getattr(emission, "cdr_zip_path", None), getattr(emission, "cdr_zip_hash", None)),
        ("PDF", getattr(emission, "pdf_path", None), getattr(emission, "pdf_hash", None)),
    )
    queued = 0
    for kind, path, digest in candidates:
        if not path or not digest:
            continue
        size = _file_size(str(path), root)
        if size is None:
            _log(
                "r2_archive_artifact_missing",
                entity_id=getattr(emission, "id", None),
                artifact_kind=kind,
            )
            continue
        if _enqueue_isolated(db, emission, kind, str(path), str(digest), size) is not None:
            queued += 1
    return queued


def enqueue_note_artifacts(db: Session, note, *, root: Path | None = None) -> int:
    if not archive_enabled():
        return 0
    if not getattr(note, "id", None) or not getattr(note, "tenant_id", None):
        return 0
    candidates = (
        ("XML", getattr(note, "xml_path", None), getattr(note, "xml_hash", None)),
        ("CDR", getattr(note, "cdr_path", None), getattr(note, "cdr_hash", None)),
        ("PDF", getattr(note, "pdf_path", None), getattr(note, "pdf_hash", None)),
    )
    queued = 0
    for kind, path, digest in candidates:
        if not path or not digest:
            continue
        size = _file_size(str(path), root)
        if size is None:
            _log(
                "r2_archive_artifact_missing",
                entity_id=getattr(note, "id", None),
                artifact_kind=kind,
            )
            continue
        if _enqueue_isolated(db, note, kind, str(path), str(digest), size) is not None:
            queued += 1
    return queued


def _public_url(base: str, object_key: str) -> str | None:
    key = object_key.strip().lstrip("/")
    if not key:
        return None
    segments = [segment for segment in key.split("/") if segment]
    if not segments or any(segment in (".", "..") for segment in segments):
        return None
    if key.lower().endswith(".zip"):
        return None
    encoded = "/".join(quote(segment, safe="") for segment in segments)
    return f"{base}/{encoded}"


def public_links_for_emissions(
    db: Session, *, tenant_id: str, emission_ids: list[str]
) -> dict[str, dict[str, str | None]]:
    empty = {emission_id: {key: None for key in PUBLIC_LINK_KEYS} for emission_id in emission_ids}
    if not emission_ids:
        return {}
    base = public_base_url()
    if not archive_enabled() or base is None:
        return empty
    try:
        rows = db.scalars(
            select(FiscalArtifactArchive).where(
                FiscalArtifactArchive.tenant_id == tenant_id,
                FiscalArtifactArchive.entity_type == "FISCAL_EMISSION",
                FiscalArtifactArchive.entity_id.in_(list(emission_ids)),
                FiscalArtifactArchive.status == "ARCHIVED",
                FiscalArtifactArchive.object_key.is_not(None),
            )
        ).all()
    except Exception as exc:  # noqa: BLE001 - reading emissions must never break on links
        _log(
            "r2_public_links_query_failed",
            tenant_id=tenant_id,
            error_type=type(exc).__name__,
        )
        return empty
    for row in rows:
        link_key = _ARTIFACT_TO_LINK.get(str(row.artifact_kind or "").upper())
        if link_key is None or row.entity_id not in empty:
            continue
        if empty[row.entity_id][link_key] is not None:
            continue
        link = _public_url(base, str(row.object_key or ""))
        if link is not None:
            empty[row.entity_id][link_key] = link
    return empty


def public_links_for_emission(
    db: Session, *, tenant_id: str, emission_id: str
) -> dict[str, str | None]:
    links = public_links_for_emissions(db, tenant_id=tenant_id, emission_ids=[emission_id])
    return links.get(emission_id, {key: None for key in PUBLIC_LINK_KEYS})


def hash_file(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)
