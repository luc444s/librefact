from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_client import CertificateAdapterRejected
from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate

LOCK_PREFIX = "configuracion:certificate"


class CertificateConflict(Exception):
    """The requested RUC is already owned by another tenant."""


class CertificateValidationError(ValueError):
    def __init__(self, message: str, *, code: str = "INVALID_CERTIFICATE") -> None:
        super().__init__(message)
        self.code = code


class CertificateMetadataWriteFailed(Exception):
    code = "METADATA_WRITE_FAILED"


class CertificateCompensationFailed(Exception):
    code = "COMPENSATION_FAILED"


def tenant_lock_key(tenant_id: str) -> str:
    return f"{LOCK_PREFIX}:tenant:{tenant_id}"


def ruc_lock_key(ruc: str) -> str:
    return f"{LOCK_PREFIX}:ruc:{ruc}"


def _lock_keys(db: Session, keys: list[str]) -> None:
    for key in sorted(set(keys)):
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": key},
        )


def get_certificate(db: Session, *, tenant_id: str) -> ConfigSunatCertificate | None:
    return db.scalar(
        select(ConfigSunatCertificate).where(ConfigSunatCertificate.tenant_id == tenant_id)
    )


def _find_by_ruc(db: Session, ruc: str) -> ConfigSunatCertificate | None:
    return db.scalar(select(ConfigSunatCertificate).where(ConfigSunatCertificate.ruc == ruc))


def _pending_cleanup_keys(row: ConfigSunatCertificate | None) -> list[str]:
    if row is None:
        return []
    keys = [ruc_lock_key(row.ruc)]
    if row.previous_ruc:
        keys.append(ruc_lock_key(row.previous_ruc))
    return keys


def _resolve_previous_ruc(
    db: Session,
    *,
    row: ConfigSunatCertificate | None,
    client: Any,
) -> None:
    """Delete a pending previous store unless another tenant now owns the RUC."""
    if row is None or not row.previous_ruc:
        return

    previous_ruc = row.previous_ruc
    owner = _find_by_ruc(db, previous_ruc)
    if owner is not None and owner.tenant_id != row.tenant_id:
        row.previous_ruc = None
        db.flush()
        return

    client.delete_certificate(previous_ruc)
    row.previous_ruc = None
    db.flush()


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    raise CertificateValidationError("El adaptador devolvió metadata incompleta.", code="INVALID_METADATA")


def _metadata_from_adapter(metadata: dict) -> dict[str, Any]:
    try:
        return {
            "subject": str(metadata["subject"]),
            "issuer": str(metadata["issuer"]),
            "serial": str(metadata["serial"]),
            "not_before": _parse_datetime(metadata["not_before"]),
            "not_after": _parse_datetime(metadata["not_after"]),
            "fingerprint_sha256": str(metadata["fingerprint_sha256"]),
        }
    except KeyError as exc:
        raise CertificateValidationError(
            "El adaptador devolvió metadata incompleta.", code="INVALID_METADATA"
        ) from exc


def import_certificate(
    db: Session,
    *,
    tenant_id: str,
    filename: str,
    p12_base64: str,
    password: str,
    ruc: str,
    sol_user: str,
    sol_password: str,
    client: Any,
) -> ConfigSunatCertificate:
    if len(ruc) != 11 or not ruc.isdigit():
        raise CertificateValidationError("El RUC debe tener 11 dígitos.", code="INVALID_RUC")

    initial = get_certificate(db, tenant_id=tenant_id)
    keys = [tenant_lock_key(tenant_id), ruc_lock_key(ruc), *_pending_cleanup_keys(initial)]
    _lock_keys(db, keys)

    current = get_certificate(db, tenant_id=tenant_id)
    # A concurrent rotation can reveal new RUC keys; acquire them before acting.
    _lock_keys(db, _pending_cleanup_keys(current))

    _resolve_previous_ruc(db, row=current, client=client)
    current = get_certificate(db, tenant_id=tenant_id)

    owner = _find_by_ruc(db, ruc)
    if owner is not None and owner.tenant_id != tenant_id:
        raise CertificateConflict("El RUC ya pertenece a otra empresa.")

    try:
        adapter_metadata = client.import_certificate(
            p12_base64=p12_base64,
            password=password,
            ruc=ruc,
            sol_user=sol_user,
            sol_password=sol_password,
        )
    except CertificateAdapterRejected as exc:
        raise CertificateValidationError(str(exc), code=exc.error_code) from exc

    metadata = _metadata_from_adapter(adapter_metadata)
    old_ruc = current.ruc if current is not None else None
    uploaded_at = _parse_datetime(adapter_metadata.get("uploaded_at") or datetime.now(UTC))

    try:
        if current is None:
            current = ConfigSunatCertificate(
                tenant_id=tenant_id,
                ruc=ruc,
                subject=metadata["subject"],
                issuer=metadata["issuer"],
                serial=metadata["serial"],
                not_before=metadata["not_before"],
                not_after=metadata["not_after"],
                fingerprint_sha256=metadata["fingerprint_sha256"],
                filename=filename,
                sol_user=sol_user,
                previous_ruc=None,
                uploaded_at=uploaded_at,
            )
            db.add(current)
        else:
            current.ruc = ruc
            current.subject = metadata["subject"]
            current.issuer = metadata["issuer"]
            current.serial = metadata["serial"]
            current.not_before = metadata["not_before"]
            current.not_after = metadata["not_after"]
            current.fingerprint_sha256 = metadata["fingerprint_sha256"]
            current.filename = filename
            current.sol_user = sol_user
            current.previous_ruc = old_ruc if old_ruc and old_ruc != ruc else None
            current.uploaded_at = uploaded_at
        db.flush()
    except Exception as exc:
        try:
            client.delete_certificate(ruc)
        except Exception as compensation_exc:
            db.rollback()
            raise CertificateCompensationFailed(
                "No se pudo revertir el almacén del certificado tras fallar la metadata."
            ) from compensation_exc
        db.rollback()
        raise CertificateMetadataWriteFailed(
            "No se pudo guardar la metadata del certificado."
        ) from exc

    if old_ruc and old_ruc != ruc:
        _cleanup_previous_store(db, row=current, previous_ruc=old_ruc, tenant_id=tenant_id, client=client)

    return current


def _cleanup_previous_store(
    db: Session,
    *,
    row: ConfigSunatCertificate,
    previous_ruc: str,
    tenant_id: str,
    client: Any,
) -> None:
    owner = _find_by_ruc(db, previous_ruc)
    if owner is not None and owner.tenant_id != tenant_id:
        row.previous_ruc = None
        db.flush()
        return

    try:
        client.delete_certificate(previous_ruc)
    except Exception:
        # Keep previous_ruc so the next PUT/DELETE retries the cleanup.
        return

    row.previous_ruc = None
    db.flush()


def delete_certificate(db: Session, *, tenant_id: str, client: Any) -> bool:
    initial = get_certificate(db, tenant_id=tenant_id)
    keys = [tenant_lock_key(tenant_id), *_pending_cleanup_keys(initial)]
    _lock_keys(db, keys)

    current = get_certificate(db, tenant_id=tenant_id)
    _lock_keys(db, _pending_cleanup_keys(current))

    _resolve_previous_ruc(db, row=current, client=client)
    current = get_certificate(db, tenant_id=tenant_id)
    if current is None:
        return False

    client.delete_certificate(current.ruc)
    try:
        db.delete(current)
        db.flush()
    except Exception as exc:
        raise CertificateMetadataWriteFailed(
            "No se pudo eliminar la metadata del certificado."
        ) from exc

    return True
