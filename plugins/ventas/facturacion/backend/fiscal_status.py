"""Fiscal outcome classification for SUNAT adapter responses.

The adapter is allowed to fail technically (HTTP error, timeout, malformed
CDR). Those failures never prove a fiscal rejection. Only a CDR that is present
and carries a non-zero response code is a fiscal rejection. Everything else is
UNCERTAIN and must be reconciled or reviewed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

ACCEPTED = "accepted"
REJECTED = "rejected"
UNCERTAIN = "uncertain"

# Fields that constitute acceptance evidence and must never be overwritten by a
# later ambiguous or conflicting consultation.
_ACCEPTANCE_FIELDS = (
    "success",
    "cdr_code",
    "sunat_code",
    "cdr_zip_base64",
    "xml_base64",
    "xml_signed_hash",
)


def cdr_code(result: dict[str, Any] | None) -> str:
    if not isinstance(result, dict):
        return ""
    value = result.get("cdr_code")
    if value is None:
        value = result.get("sunat_code")
    return str(value) if value is not None else ""


def classify_result(result: dict[str, Any] | None) -> str:
    """Return accepted, rejected or uncertain without inventing a rejection."""
    if not isinstance(result, dict):
        return UNCERTAIN
    code = cdr_code(result)
    status = str(result.get("status") or "").lower()
    has_cdr = bool(result.get("cdr_zip_base64"))
    if code == "0" and (
        result.get("success") is True
        or has_cdr
        or status in ("accepted", "accepted_with_observations")
    ):
        return ACCEPTED
    if result.get("success") is True and status in (
        "accepted",
        "accepted_with_observations",
    ):
        return ACCEPTED
    # Only a numeric SUNAT CDR code can be a fiscal rejection. Transport or
    # client error labels such as "HTTP", "Client", "TIMEOUT" or
    # "env:Client" are technical failures and must remain UNCERTAIN.
    if code.isdigit() and code != "0" and (has_cdr or status == "rejected"):
        return REJECTED
    return UNCERTAIN


def has_valid_accepted_evidence(
    stored: dict[str, Any] | None,
    *,
    root: Path,
    cdr_path: str | None = None,
    cdr_hash: str | None = None,
) -> bool:
    """Check acceptance evidence already persisted for a document."""
    if not isinstance(stored, dict) or cdr_code(stored) != "0":
        return False
    if stored.get("cdr_zip_base64"):
        return True
    if not cdr_path or not cdr_hash:
        return False
    path = (root / str(cdr_path)).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == cdr_hash


def preserved_accepted_response(
    previous: dict[str, Any] | None,
    current: dict[str, Any] | None,
    *,
    reason: str,
) -> dict[str, Any]:
    """Merge a later consultation without downgrading recorded acceptance."""
    merged = dict(previous or {})
    for key, value in (current or {}).items():
        if key in _ACCEPTANCE_FIELDS:
            continue
        if value is not None:
            merged[key] = value
    merged["preserved_accepted"] = True
    merged["preserved_reason"] = reason
    return merged
