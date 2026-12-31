from __future__ import annotations

import logging
import os
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.orm import Session

from plugins.configuracion.backend import r2_archive_client
from plugins.configuracion.backend.r2_archive_client import (
    R2BackfillInProgressError,
    R2ControlInvalidResponseError,
    R2ControlUnavailableError,
)

logger = logging.getLogger(__name__)

TRUTHY = {"1", "true", "yes", "on"}
FALSY = {"0", "false", "no", "off"}
COUNT_KEYS = ("pending", "running", "retry_wait", "archived", "failed", "cancelled")
MAX_FAILURES = 10


class R2ArchiveDisabledError(Exception):
    def __init__(self, message: str = "El archivo R2 está deshabilitado.") -> None:
        super().__init__(message)
        self.code = "R2_ARCHIVING_DISABLED"


def archive_flag_state() -> tuple[bool, bool]:
    """Return (enabled, config_error) with the same semantics as the Rust service."""
    raw = os.environ.get("LIBREFACT_R2_ARCHIVE_ENABLED")
    if raw is None:
        return False, False
    value = raw.strip().lower()
    if value in TRUTHY:
        return True, False
    if value in FALSY:
        return False, False
    return False, True


def archive_enabled() -> bool:
    return archive_flag_state()[0]


def public_base_url_configured() -> bool:
    raw = (os.environ.get("LIBREFACT_R2_PUBLIC_BASE_URL") or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and not parsed.query
        and not parsed.fragment
        and not parsed.username
        and parsed.password is None
    )


def ensure_enabled() -> None:
    enabled, config_error = archive_flag_state()
    if config_error or not enabled:
        raise R2ArchiveDisabledError()


def queue_counts(db: Session, *, tenant_id: str) -> dict[str, int]:
    rows = db.execute(
        text(
            "SELECT status, COUNT(*) AS count FROM fiscal_artifact_archives "
            "WHERE tenant_id = :tenant_id GROUP BY status"
        ),
        {"tenant_id": tenant_id},
    ).all()
    counts = {key: 0 for key in COUNT_KEYS}
    for row in rows:
        status = str(row[0] or "").strip().lower()
        if status in counts:
            counts[status] = int(row[1])
    counts["total"] = sum(counts[key] for key in COUNT_KEYS)
    return counts


def latest_failures(db: Session, *, tenant_id: str) -> list[dict]:
    rows = db.execute(
        text(
            "SELECT id, entity_type, entity_id, artifact_kind, document_type, series, "
            "number, last_error_code, last_error_message, updated_at "
            "FROM fiscal_artifact_archives "
            "WHERE tenant_id = :tenant_id AND status = 'FAILED' "
            "ORDER BY updated_at DESC LIMIT :limit"
        ),
        {"tenant_id": tenant_id, "limit": MAX_FAILURES},
    ).mappings().all()
    return [
        {
            "id": row["id"],
            "entity_type": row["entity_type"],
            "entity_id": row["entity_id"],
            "artifact_kind": row["artifact_kind"],
            "document_type": row["document_type"],
            "series": row["series"],
            "number": row["number"],
            "error_code": row["last_error_code"],
            "error_message": row["last_error_message"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def get_status(db: Session, *, tenant_id: str) -> dict:
    enabled, config_error = archive_flag_state()
    return {
        "enabled": enabled,
        "config_error": config_error,
        "public_base_url_configured": public_base_url_configured(),
        "counts": queue_counts(db, tenant_id=tenant_id),
        "failures": latest_failures(db, tenant_id=tenant_id),
    }


def check_connection() -> dict:
    ensure_enabled()
    result = r2_archive_client.check_connection()
    logger.info(
        "r2_archive_connection_check",
        extra={
            "event": "r2_archive_connection_check",
            "ok": result.get("ok"),
            "latency_ms": result.get("latency_ms"),
            "error_code": result.get("error_code"),
        },
    )
    return result


def start_backfill(*, tenant_id: str) -> dict:
    ensure_enabled()
    result = r2_archive_client.start_backfill(tenant_id)
    logger.info(
        "r2_archive_manual_backfill",
        extra={"event": "r2_archive_manual_backfill", "tenant_id": tenant_id, "status": "RUNNING"},
    )
    return result


def backfill_status() -> dict:
    try:
        return r2_archive_client.get_backfill_status()
    except (R2ControlUnavailableError, R2ControlInvalidResponseError):
        return {
            "status": "UNAVAILABLE",
            "started_at": None,
            "finished_at": None,
            "summary": None,
            "error_code": "R2_CONTROL_UNAVAILABLE",
            "message": "El servicio de archivo R2 no está disponible.",
        }



def sync_pdfs(db: Session, *, tenant_id: str) -> dict:
    ensure_enabled()
    from plugins.ventas.facturacion.backend.services import pdf_sync

    result = pdf_sync.sync_tenant_pdfs(db, tenant_id=tenant_id)
    logger.info(
        "r2_pdf_sync",
        extra={"event": "r2_pdf_sync", "tenant_id": tenant_id, **result},
    )
    return result


def retry_failed(db: Session, *, tenant_id: str) -> dict:
    ensure_enabled()
    result = db.execute(
        text(
            "UPDATE fiscal_artifact_archives SET "
            "status = 'PENDING', attempt_count = 0, available_at = CURRENT_TIMESTAMP, "
            "locked_by = NULL, locked_until = NULL, "
            "last_error_code = NULL, last_error_message = NULL, updated_at = CURRENT_TIMESTAMP "
            "WHERE tenant_id = :tenant_id AND status = 'FAILED'"
        ),
        {"tenant_id": tenant_id},
    )
    return {"requeued": int(result.rowcount or 0)}


__all__ = [
    "R2ArchiveDisabledError",
    "R2BackfillInProgressError",
    "R2ControlInvalidResponseError",
    "R2ControlUnavailableError",
    "archive_enabled",
    "backfill_status",
    "check_connection",
    "ensure_enabled",
    "get_status",
    "retry_failed",
    "start_backfill",
    "sync_pdfs",
]
