"""Controlled reissue of REJECTED 3111 emissions caused by free-line IGV bug.

This module is deliberately explicit and opt-in: it only inspects/reissues
emissions whose original rejection is proven to be SUNAT code 3111 with the
free-line 9996/TaxAmount=0 evidence, preserves previous XML/CDR under the audit
directory, and requires explicit confirmation plus configuration before
reusing the original correlative.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import emissions as emissions_service

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
MAX_AGE_ENV = "LIBREFACT_REISSUE_3111_MAX_AGE_HOURS"
ALLOW_SAME_CORRELATIVE_ENV = "LIBREFACT_REISSUE_3111_ALLOW_SAME_CORRELATIVE"
DEFAULT_MAX_AGE_HOURS = 72
MAX_BATCH_LIMIT = 20
DEFAULT_BATCH_LIMIT = 5
FREE_TAX_AFFECTATIONS = frozenset({"11", "12", "13", "14", "15", "16"})
REISSUE_CDR_CODE = "3111"
BUG_TAX_SCHEME_ID = "9996"

# Optional monkeypatch seam: tests may replace ``reissue.retry_emission``.
retry_emission = None

_SQLITE_LOCKS_GUARD = threading.Lock()
_SQLITE_LOCKS: set[str] = set()


class ReissueConflictError(ValueError):
    """The emission is not eligible or reissue was not explicitly allowed."""

    def __init__(self, message: str, reasons: list[str] | None = None):
        super().__init__(message)
        self.reasons = list(reasons or [message])


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _descendant_text(element: ElementTree.Element, local_name: str) -> str | None:
    for child in element.iter():
        if _local_name(child.tag) == local_name and child.text is not None:
            value = child.text.strip()
            if value:
                return value
    return None


def _parse_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not parsed.is_finite():
        return None
    return parsed


def _normalize_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def max_age_hours() -> float:
    raw = os.getenv(MAX_AGE_ENV)
    if raw is None or str(raw).strip() == "":
        return float(DEFAULT_MAX_AGE_HOURS)
    try:
        value = float(str(raw).strip())
    except ValueError:
        return float(DEFAULT_MAX_AGE_HOURS)
    if value < 0 or value != value or value in (float("inf"), float("-inf")):
        return float(DEFAULT_MAX_AGE_HOURS)
    return value


def same_correlative_allowed() -> bool:
    raw = str(os.getenv(ALLOW_SAME_CORRELATIVE_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _project_roots() -> tuple[Path, ...]:
    roots = [Path(_PROJECT_ROOT)]
    other = Path(emissions_service._PROJECT_ROOT)
    if other not in roots:
        roots.append(other)
    return tuple(roots)


def _resolve_emission_root(emission: FiscalEmission) -> Path:
    relative = getattr(emission, "xml_path", None)
    if relative:
        for root in _project_roots():
            candidate = (root / relative).resolve()
            if candidate.is_file():
                return root
    return Path(_PROJECT_ROOT)


def _resolve_stored_path(root: Path, relative: str | None, storage_area: str) -> Path | None:
    if not relative:
        return None
    raw = Path(str(relative))
    absolute = raw if raw.is_absolute() else root / raw
    resolved = absolute.resolve()
    allowed_root = (root / "storage" / "sunat" / storage_area).resolve()
    if allowed_root != resolved and allowed_root not in resolved.parents:
        return None
    return resolved


def _looks_like_buggy_free_line(xml_bytes: bytes) -> tuple[bool, list[int]]:
    """Return whether the XML has a line with 9996 + free affectation and zero IGV."""
    try:
        root = ElementTree.fromstring(xml_bytes)
    except (ElementTree.ParseError, ValueError):
        return False, []

    lines = [element for element in root.iter() if _local_name(element.tag) == "InvoiceLine"]
    containers = lines or [root]
    matched_lines: list[int] = []
    for index, container in enumerate(containers, start=1):
        for subtotal in container.iter():
            if _local_name(subtotal.tag) != "TaxSubtotal":
                continue
            tax_scheme = next(
                (child for child in subtotal.iter() if _local_name(child.tag) == "TaxScheme"),
                None,
            )
            if tax_scheme is None:
                continue
            scheme_id = _descendant_text(tax_scheme, "ID")
            if scheme_id != BUG_TAX_SCHEME_ID:
                continue
            affectation = _descendant_text(subtotal, "TaxExemptionReasonCode")
            if affectation not in FREE_TAX_AFFECTATIONS:
                continue
            taxable = _parse_decimal(_descendant_text(subtotal, "TaxableAmount"))
            tax_amount = _parse_decimal(_descendant_text(subtotal, "TaxAmount"))
            if taxable is None or tax_amount is None:
                continue
            if taxable > 0 and tax_amount == 0:
                matched_lines.append(index)
                break
    return bool(matched_lines), sorted(set(matched_lines))


def _cdr_evidence_text(emission: FiscalEmission) -> str:
    parts = [
        getattr(emission, "cdr_description", None),
        getattr(emission, "cdr_observations_json", None),
        getattr(emission, "sunat_description", None),
        getattr(emission, "sunat_notes", None),
    ]
    return " ".join(str(part) for part in parts if part)


def _has_accepted_cdr(emission: FiscalEmission, root: Path) -> bool:
    code = str(getattr(emission, "cdr_response_code", "") or "").strip()
    if code == "0":
        return True
    cdr_path = _resolve_stored_path(root, getattr(emission, "cdr_zip_path", None), "cdr")
    if cdr_path is None or not cdr_path.is_file():
        return False
    try:
        parsed = emissions_service._parse_cdr_zip(cdr_path.read_bytes())
    except Exception:  # noqa: BLE001 - unreadable historical CDR is not acceptance
        return False
    return bool(parsed.get("accepted")) or str(parsed.get("response_code") or "") == "0"


def _xml_file_valid(emission: FiscalEmission, root: Path) -> tuple[Path | None, bytes | None, str | None]:
    xml_path = _resolve_stored_path(root, getattr(emission, "xml_path", None), "xml")
    if xml_path is None or not xml_path.is_file():
        return None, None, "XML previo no encontrado en storage"
    try:
        content = xml_path.read_bytes()
    except OSError:
        return None, None, "XML previo no legible en storage"
    if not content:
        return None, None, "XML previo vacío"
    expected_hash = getattr(emission, "xml_signed_hash", None)
    if expected_hash and hashlib.sha256(content).hexdigest() != expected_hash:
        return None, None, "XML previo no coincide con su hash"
    return xml_path, content, None


def inspect_reissue_3111(
    db: Session,
    emission: FiscalEmission,
    *,
    confirm_reuse_correlative: bool = False,
    allow_same_correlative: bool | None = None,
    now: datetime | None = None,
    max_age_hours_value: float | None = None,
) -> dict:
    """Inspect one emission without mutating anything.

    ``eligible`` reflects strict fiscal/bug evidence eligibility.  Reuse of the
    original correlative is reported separately via ``correlative_allowed`` and
    ``ready`` (eligible AND correlative allowed).
    """
    root = _resolve_emission_root(emission)
    reasons: list[str] = []
    data_reasons: list[str] = []
    evidence: dict = {"xml_lines": [], "xml_path": None}

    status = str(getattr(emission, "status", "") or "").upper()
    document_type = str(getattr(emission, "document_type", "") or "").upper()
    if status != "REJECTED":
        data_reasons.append(f"Estado {status or 'desconocido'} no es REJECTED")
    if document_type not in ("FACTURA", "BOLETA"):
        data_reasons.append(f"Tipo de documento {document_type or 'desconocido'} no reemisible")

    cdr_code = str(getattr(emission, "cdr_response_code", "") or "").strip()
    if cdr_code != REISSUE_CDR_CODE:
        data_reasons.append(f"CDR {cdr_code or 'ausente'} no es {REISSUE_CDR_CODE}")

    cdr_text = _cdr_evidence_text(emission)
    if BUG_TAX_SCHEME_ID not in cdr_text:
        data_reasons.append("CDR sin evidencia del tributo 9996")

    if _has_accepted_cdr(emission, root):
        data_reasons.append("Existe CDR final de aceptación")

    attempt_count = getattr(emission, "attempt_count", 0) or 0
    if attempt_count < 1:
        data_reasons.append("attempt_count debe ser >= 1")

    reference_time = _normalize_datetime(
        getattr(emission, "last_attempt_at", None)
        or getattr(emission, "created_at", None)
    )
    limit_hours = max_age_hours() if max_age_hours_value is None else max_age_hours_value
    current_time = _normalize_datetime(now) or datetime.now(UTC)
    if reference_time is None:
        data_reasons.append("Sin fecha de último intento/creación")
    else:
        age = current_time - reference_time
        if age > timedelta(hours=limit_hours):
            data_reasons.append(
                f"Antigüedad {age.total_seconds() / 3600:.1f}h excede el plazo de {limit_hours:g}h"
            )

    xml_file, xml_bytes, xml_error = _xml_file_valid(emission, root)
    if xml_error:
        data_reasons.append(xml_error)
        evidence["xml_path"] = getattr(emission, "xml_path", None)
    else:
        evidence["xml_path"] = getattr(emission, "xml_path", None)
        has_bug_evidence, matched_lines = _looks_like_buggy_free_line(xml_bytes or b"")
        evidence["xml_lines"] = matched_lines
        if not has_bug_evidence:
            data_reasons.append(
                "XML previo sin línea gratuita gravada (11-16) con tributo 9996, "
                "TaxableAmount > 0 y TaxAmount = 0.00"
            )

    env_allowed = same_correlative_allowed() if allow_same_correlative is None else bool(allow_same_correlative)
    correlative_reasons: list[str] = []
    if not confirm_reuse_correlative:
        correlative_reasons.append(
            "Reutilización de correlativo no confirmada (confirm_reuse_correlative=true)"
        )
    if not env_allowed:
        correlative_reasons.append(
            f"Reutilización de correlativo no habilitada ({ALLOW_SAME_CORRELATIVE_ENV}=1)"
        )

    reasons = [*data_reasons, *correlative_reasons]
    eligible = not data_reasons
    correlative_allowed = confirm_reuse_correlative and env_allowed
    ready = eligible and correlative_allowed
    return {
        "emission_id": getattr(emission, "id", None),
        "status": status or None,
        "document_type": document_type or None,
        "document_series": getattr(emission, "document_series", None),
        "document_number": getattr(emission, "document_number", None),
        "eligible": eligible,
        "correlative_allowed": correlative_allowed,
        "ready": ready,
        "blocked": not ready,
        "reasons": reasons,
        "data_reasons": data_reasons,
        "correlative_reasons": correlative_reasons,
        "evidence": evidence,
    }


def _candidate_statement(*, tenant_id: str, emission_id: str | None, limit: int):
    statement = (
        select(FiscalEmission)
        .where(
            FiscalEmission.tenant_id == tenant_id,
            FiscalEmission.status == "REJECTED",
            FiscalEmission.document_type.in_(("FACTURA", "BOLETA")),
            FiscalEmission.cdr_response_code == REISSUE_CDR_CODE,
        )
        .order_by(FiscalEmission.created_at, FiscalEmission.id)
    )
    if emission_id is not None:
        statement = statement.where(FiscalEmission.id == emission_id)
    return statement.limit(limit)


def list_reissue_3111_candidates(
    db: Session,
    *,
    tenant_id: str,
    emission_id: str | None = None,
    limit: int = DEFAULT_BATCH_LIMIT,
    confirm_reuse_correlative: bool = False,
    allow_same_correlative: bool | None = None,
    now: datetime | None = None,
    ready_only: bool = False,
) -> list[dict]:
    """Return inspection results for REJECTED/3111 emissions, read-only."""
    safe_limit = max(1, min(int(limit or DEFAULT_BATCH_LIMIT), MAX_BATCH_LIMIT))
    if emission_id is not None:
        emission = db.scalar(
            select(FiscalEmission).where(
                FiscalEmission.id == emission_id,
                FiscalEmission.tenant_id == tenant_id,
            )
        )
        emissions = [emission] if emission is not None else []
    else:
        emissions = list(
            db.scalars(
                _candidate_statement(
                    tenant_id=tenant_id, emission_id=None, limit=safe_limit
                )
            )
        )
    results = []
    for emission in emissions:
        inspection = inspect_reissue_3111(
            db,
            emission,
            confirm_reuse_correlative=confirm_reuse_correlative,
            allow_same_correlative=allow_same_correlative,
            now=now,
        )
        if ready_only and not inspection["ready"]:
            continue
        results.append(inspection)
    return results


def _safe_archive_name(emission_id: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(emission_id))


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with open(temporary, "wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def archive_previous_artifacts(
    emission: FiscalEmission,
    *,
    now: datetime | None = None,
    root: Path | None = None,
) -> dict:
    """Copy previous XML/CDR to the audit directory and write metadata.json.

    Originals are never removed here.  Files are copied atomically and verified
    by SHA-256 before the summary is returned.
    """
    project_root = Path(root) if root is not None else _resolve_emission_root(emission)
    current_time = _normalize_datetime(now) or datetime.now(UTC)
    stamp = current_time.strftime("%Y%m%dT%H%M%S%fZ")
    xml_path = _resolve_stored_path(project_root, getattr(emission, "xml_path", None), "xml")
    cdr_path = _resolve_stored_path(project_root, getattr(emission, "cdr_zip_path", None), "cdr")
    if xml_path is None or not xml_path.is_file():
        raise ReissueConflictError("XML previo no encontrado para archivar")
    xml_bytes = xml_path.read_bytes()
    xml_hash = hashlib.sha256(xml_bytes).hexdigest()

    archive_dir = (
        project_root
        / "storage"
        / "sunat"
        / "audit"
        / "rejected"
        / _safe_archive_name(emission.id)
    )
    archive_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{stamp}-{xml_hash}"
    archived_xml_path = archive_dir / f"{base_name}.xml"
    _write_atomic(archived_xml_path, xml_bytes)
    if hashlib.sha256(archived_xml_path.read_bytes()).hexdigest() != xml_hash:
        raise ReissueConflictError("No se pudo verificar la copia de auditoría del XML")

    archived_cdr_path: Path | None = None
    cdr_hash: str | None = None
    cdr_size: int | None = None
    if cdr_path is not None and cdr_path.is_file():
        cdr_bytes = cdr_path.read_bytes()
        cdr_hash = hashlib.sha256(cdr_bytes).hexdigest()
        cdr_size = len(cdr_bytes)
        archived_cdr_path = archive_dir / f"{base_name}.zip"
        _write_atomic(archived_cdr_path, cdr_bytes)
        if hashlib.sha256(archived_cdr_path.read_bytes()).hexdigest() != cdr_hash:
            raise ReissueConflictError("No se pudo verificar la copia de auditoría del CDR")

    metadata = {
        "reason": "REISSUE_3111",
        "archived_at": current_time.isoformat(),
        "emission_id": getattr(emission, "id", None),
        "tenant_id": getattr(emission, "tenant_id", None),
        "order_id": getattr(emission, "order_id", None),
        "document_type": getattr(emission, "document_type", None),
        "document_series": getattr(emission, "document_series", None),
        "document_number": getattr(emission, "document_number", None),
        "status": getattr(emission, "status", None),
        "cdr_response_code": getattr(emission, "cdr_response_code", None),
        "cdr_description": getattr(emission, "cdr_description", None),
        "cdr_observations_json": getattr(emission, "cdr_observations_json", None),
        "attempt_count": getattr(emission, "attempt_count", None),
        "last_attempt_at": (
            value.isoformat()
            if (value := _normalize_datetime(getattr(emission, "last_attempt_at", None)))
            else None
        ),
        "created_at": (
            value.isoformat()
            if (value := _normalize_datetime(getattr(emission, "created_at", None)))
            else None
        ),
        "xml": {
            "source_path": str(getattr(emission, "xml_path", None) or ""),
            "archived_path": str(archived_xml_path.relative_to(project_root)),
            "sha256": xml_hash,
            "size": len(xml_bytes),
        },
        "cdr": (
            {
                "source_path": str(getattr(emission, "cdr_zip_path", None) or ""),
                "archived_path": str(archived_cdr_path.relative_to(project_root)),
                "sha256": cdr_hash,
                "size": cdr_size,
            }
            if archived_cdr_path is not None
            else None
        ),
    }
    metadata_path = archive_dir / "metadata.json"
    _write_atomic(
        metadata_path,
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"),
    )
    return {
        "archive_dir": str(archive_dir.relative_to(project_root)),
        "xml_path": str(archived_xml_path.relative_to(project_root)),
        "cdr_path": (
            str(archived_cdr_path.relative_to(project_root))
            if archived_cdr_path is not None
            else None
        ),
        "metadata_path": str(metadata_path.relative_to(project_root)),
        "metadata": metadata,
    }


def _advisory_lock_key(emission_id: str) -> int:
    digest = hashlib.sha256(str(emission_id).encode("utf-8")).digest()[:8]
    value = int.from_bytes(digest, "big", signed=False)
    if value >= 2**63:
        value -= 2**64
    return value


def _dialect_name(db: Session) -> str:
    try:
        bind = db.get_bind()
        return str(bind.dialect.name)
    except Exception:  # noqa: BLE001 - lightweight test doubles
        return "sqlite"


def _try_acquire_lock(db: Session, emission_id: str) -> bool:
    if _dialect_name(db) == "postgresql":
        key = _advisory_lock_key(emission_id)
        try:
            return bool(
                db.scalar(
                    text("SELECT pg_try_advisory_xact_lock(:key)"),
                    {"key": key},
                )
            )
        except Exception:  # noqa: BLE001 - fail closed when locking is unavailable
            return False
    key = _advisory_lock_key(emission_id)
    with _SQLITE_LOCKS_GUARD:
        if key in _SQLITE_LOCKS:
            return False
        _SQLITE_LOCKS.add(key)
        return True


def _release_lock(db: Session, emission_id: str) -> None:
    if _dialect_name(db) == "postgresql":
        return
    key = _advisory_lock_key(emission_id)
    with _SQLITE_LOCKS_GUARD:
        _SQLITE_LOCKS.discard(key)


def _clear_xml_cdr_metadata(emission: FiscalEmission) -> None:
    for field in (
        "xml_filename",
        "xml_signed_hash",
        "xml_path",
        "xml_size",
        "xml_saved_at",
        "cdr_zip_base64",
        "cdr_zip_path",
        "cdr_zip_hash",
        "cdr_zip_size",
        "cdr_response_code",
        "cdr_description",
        "cdr_observations_json",
        "cdr_saved_at",
    ):
        if hasattr(emission, field):
            setattr(emission, field, None)


def _remove_paths(paths: list[Path]) -> None:
    for path in paths:
        if path is not None and path.is_file():
            path.unlink()


def _result_entry(
    emission: FiscalEmission,
    *,
    reissued: bool,
    reason: str | None = None,
) -> dict:
    return {
        "emission_id": getattr(emission, "id", None),
        "status": getattr(emission, "status", None),
        "reissued": reissued,
        "reason": reason or "",
    }


def reissue_3111(
    db: Session,
    emission: FiscalEmission,
    *,
    confirm_reuse_correlative: bool,
    now: datetime | None = None,
) -> dict:
    """Reissue one eligible REJECTED/3111 emission, reusing its correlative."""
    if not confirm_reuse_correlative:
        raise ReissueConflictError(
            "Se requiere confirm_reuse_correlative=true para reemitir"
        )
    if not same_correlative_allowed():
        raise ReissueConflictError(
            f"Reutilización de correlativo no habilitada ({ALLOW_SAME_CORRELATIVE_ENV}=1)"
        )

    inspection = inspect_reissue_3111(
        db,
        emission,
        confirm_reuse_correlative=True,
        allow_same_correlative=True,
        now=now,
    )
    if not inspection["ready"]:
        reasons = inspection["reasons"] or ["Emisión no elegible para reemisión 3111"]
        raise ReissueConflictError("; ".join(reasons), inspection["reasons"])

    if not _try_acquire_lock(db, emission.id):
        return _result_entry(
            emission, reissued=False, reason="Emisión bloqueada por otra reemisión"
        )
    try:
        # Re-check under the lock: another worker may have completed meanwhile.
        if hasattr(db, "refresh"):
            db.refresh(emission)
        current = inspect_reissue_3111(
            db,
            emission,
            confirm_reuse_correlative=True,
            allow_same_correlative=True,
            now=now,
        )
        if not current["ready"]:
            reasons = current["reasons"] or ["Emisión ya no es REJECTED/3111"]
            if str(getattr(emission, "status", "") or "").upper() != "REJECTED":
                return _result_entry(
                    emission, reissued=False, reason="; ".join(reasons)
                )
            raise ReissueConflictError("; ".join(reasons), current["reasons"])

        root = _resolve_emission_root(emission)
        original_paths = [
            _resolve_stored_path(root, getattr(emission, "xml_path", None), "xml"),
            _resolve_stored_path(root, getattr(emission, "cdr_zip_path", None), "cdr"),
        ]
        archive_previous_artifacts(emission, now=now, root=root)
        _clear_xml_cdr_metadata(emission)
        _remove_paths([path for path in original_paths if path is not None])
        db.flush()

        retry = retry_emission or emissions_service.retry_emission
        updated = retry(
            db,
            tenant_id=emission.tenant_id,
            emission_id=emission.id,
        )
        if updated is None:
            updated = emission
        if hasattr(db, "commit"):
            db.commit()
        return _result_entry(updated, reissued=True, reason="Reemisión 3111 ejecutada")
    except Exception:
        if hasattr(db, "rollback"):
            try:
                db.rollback()
            except Exception:  # noqa: BLE001 - preserve original failure
                pass
        raise
    finally:
        _release_lock(db, emission.id)


def dry_run_reissue_3111(
    db: Session,
    *,
    tenant_id: str,
    emission_id: str | None = None,
    limit: int = DEFAULT_BATCH_LIMIT,
    confirm_reuse_correlative: bool = False,
    now: datetime | None = None,
) -> dict:
    """Report eligibility/blocking reasons without mutating DB or files."""
    results = list_reissue_3111_candidates(
        db,
        tenant_id=tenant_id,
        emission_id=emission_id,
        limit=limit,
        confirm_reuse_correlative=confirm_reuse_correlative,
        now=now,
    )
    candidates = [
        {
            "emission_id": item["emission_id"],
            "status": item["status"],
            "document_type": item["document_type"],
            "document_series": item["document_series"],
            "document_number": item["document_number"],
        }
        for item in results
        if item["ready"]
    ]
    return {
        "dry_run": True,
        "processed": 0,
        "candidates": candidates,
        "results": results,
    }


def reissue_3111_batch(
    db: Session,
    *,
    tenant_id: str,
    emission_id: str | None = None,
    limit: int = DEFAULT_BATCH_LIMIT,
    confirm_reuse_correlative: bool = False,
    now: datetime | None = None,
) -> dict:
    """Run the controlled live reissue for one emission or a bounded batch."""
    if not confirm_reuse_correlative:
        raise ReissueConflictError(
            "Se requiere confirm_reuse_correlative=true para reemitir"
        )
    if not same_correlative_allowed():
        raise ReissueConflictError(
            f"Reutilización de correlativo no habilitada ({ALLOW_SAME_CORRELATIVE_ENV}=1)"
        )

    if emission_id is not None:
        emission = db.scalar(
            select(FiscalEmission).where(
                FiscalEmission.id == emission_id,
                FiscalEmission.tenant_id == tenant_id,
            )
        )
        if emission is None:
            raise ReissueConflictError("Emisión no encontrada")
        inspection = inspect_reissue_3111(
            db,
            emission,
            confirm_reuse_correlative=True,
            allow_same_correlative=True,
            now=now,
        )
        if not inspection["ready"]:
            reasons = inspection["reasons"] or ["Emisión no elegible para reemisión 3111"]
            raise ReissueConflictError("; ".join(reasons), inspection["reasons"])
        result = reissue_3111(
            db,
            emission,
            confirm_reuse_correlative=True,
            now=now,
        )
        results = [result]
        return {
            "dry_run": False,
            "processed": 1 if result.get("reissued") else 0,
            "results": results,
        }

    safe_limit = max(1, min(int(limit or DEFAULT_BATCH_LIMIT), MAX_BATCH_LIMIT))
    candidates = list(
        db.scalars(
            select(FiscalEmission)
            .where(
                FiscalEmission.tenant_id == tenant_id,
                FiscalEmission.status == "REJECTED",
                FiscalEmission.document_type.in_(("FACTURA", "BOLETA")),
                FiscalEmission.cdr_response_code == REISSUE_CDR_CODE,
            )
            .order_by(FiscalEmission.created_at, FiscalEmission.id)
        )
    )
    results: list[dict] = []
    for emission in candidates:
        if len(results) >= safe_limit:
            break
        inspection = inspect_reissue_3111(
            db,
            emission,
            confirm_reuse_correlative=True,
            allow_same_correlative=True,
            now=now,
        )
        if not inspection["ready"]:
            continue
        try:
            result = reissue_3111(
                db,
                emission,
                confirm_reuse_correlative=True,
                now=now,
            )
            results.append(result)
        except ReissueConflictError as exc:
            results.append(
                _result_entry(emission, reissued=False, reason=str(exc))
            )
        except Exception as exc:  # noqa: BLE001 - isolate failures per emission
            if hasattr(db, "rollback"):
                db.rollback()
            results.append(
                _result_entry(
                    emission,
                    reissued=False,
                    reason=f"Error al reemitir: {type(exc).__name__}",
                )
            )
    return {
        "dry_run": False,
        "processed": sum(1 for item in results if item.get("reissued")),
        "results": results,
    }
