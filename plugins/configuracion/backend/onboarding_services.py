from __future__ import annotations

import base64
import binascii
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from plugins.configuracion.backend import certificate_client, onboarding_runner
from plugins.configuracion.backend.certificate_client import (
    CertificateAdapterUnavailable,
)
from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.certificate_services import (
    CertificateCompensationFailed,
    CertificateConflict,
    CertificateMetadataWriteFailed,
    CertificateValidationError,
    get_certificate,
    import_certificate,
)
from plugins.configuracion.backend.models import new_uuid, utc_now
from plugins.configuracion.backend.onboarding_models import ConfigFiscalOnboarding
from plugins.configuracion.backend.onboarding_runner import (
    OnboardingRunnerError,
    OnboardingRunnerTimeout,
)
from plugins.configuracion.backend.onboarding_schemas import OnboardingRead

TIPO_DOC_DNI = "1"
CLAVE_RE = re.compile(r"^[A-Za-z0-9+\-_,@*]+$")
LOCK_PREFIX = "configuracion:onboarding"


class OnboardingError(Exception):
    def __init__(self, message: str, *, code: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _sanitize(message: str | None, secrets: list[str]) -> str:
    return onboarding_runner.sanitize_error_message(message, secrets)


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


@dataclass(frozen=True)
class SecondaryIdentity:
    tipo_doc: str
    num_doc: str
    nombres: str
    apellidos: str
    email: str
    usuario: str
    clave: str = field(repr=False)


def load_secondary_identity(authenticated_email: str | None) -> SecondaryIdentity:
    """Valida la identidad del usuario secundario desde el despliegue."""
    tipo_doc = _env("LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC") or TIPO_DOC_DNI
    num_doc = _env("LIBREFACT_ONBOARDING_SECONDARY_DNI")
    nombres = _env("LIBREFACT_ONBOARDING_SECONDARY_NOMBRES")
    apellidos = _env("LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS")
    email = _env("LIBREFACT_ONBOARDING_SECONDARY_EMAIL") or (
        (authenticated_email or "").strip()
    )
    usuario = _env("LIBREFACT_ONBOARDING_SECONDARY_USER")
    clave = os.getenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", "").strip()

    faltantes = [
        name
        for name, value in (
            ("LIBREFACT_ONBOARDING_SECONDARY_DNI", num_doc),
            ("LIBREFACT_ONBOARDING_SECONDARY_USER", usuario),
            ("LIBREFACT_ONBOARDING_SECONDARY_PASS", clave),
        )
        if not value
    ]
    if faltantes:
        raise OnboardingError(
            "Falta configuración de onboarding: " + ", ".join(faltantes),
            code="INVALID_ONBOARDING_CONFIG",
            status_code=400,
        )
    if tipo_doc != TIPO_DOC_DNI and not (nombres and apellidos):
        raise OnboardingError(
            "Para documentos distintos a DNI define "
            "LIBREFACT_ONBOARDING_SECONDARY_NOMBRES y "
            "LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS.",
            code="INVALID_ONBOARDING_CONFIG",
            status_code=400,
        )
    if len(usuario) != 8:
        raise OnboardingError(
            "LIBREFACT_ONBOARDING_SECONDARY_USER debe tener exactamente 8 caracteres.",
            code="INVALID_ONBOARDING_CONFIG",
            status_code=400,
        )
    if not 8 <= len(clave) <= 12:
        raise OnboardingError(
            "LIBREFACT_ONBOARDING_SECONDARY_PASS debe tener entre 8 y 12 caracteres.",
            code="INVALID_ONBOARDING_CONFIG",
            status_code=400,
        )
    if not CLAVE_RE.fullmatch(clave):
        raise OnboardingError(
            "LIBREFACT_ONBOARDING_SECONDARY_PASS contiene caracteres no admitidos por SUNAT.",
            code="INVALID_ONBOARDING_CONFIG",
            status_code=400,
        )
    return SecondaryIdentity(
        tipo_doc=tipo_doc,
        num_doc=num_doc,
        nombres=nombres,
        apellidos=apellidos,
        email=email,
        usuario=usuario,
        clave=clave,
    )


def _get_row(db: Session, tenant_id: str) -> ConfigFiscalOnboarding | None:
    return db.scalar(
        select(ConfigFiscalOnboarding).where(
            ConfigFiscalOnboarding.tenant_id == tenant_id
        )
    )


def _lock_tenant(db: Session, tenant_id: str) -> None:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"{LOCK_PREFIX}:tenant:{tenant_id}"},
    )


def _status_from(db: Session, tenant_id: str) -> OnboardingRead:
    certificate = get_certificate(db, tenant_id=tenant_id)
    row = _get_row(db, tenant_id)
    if row is None:
        status = "COMPLETED" if certificate is not None else "PENDING"
        return OnboardingRead(
            required=certificate is None,
            status=status,
            certificate_configured=certificate is not None,
            secondary_user_configured=False,
        )
    status = row.status
    if certificate is not None and status == "RUNNING":
        status = "COMPLETED"
    return OnboardingRead(
        required=certificate is None,
        status=status,
        certificate_configured=certificate is not None,
        secondary_user_configured=bool(row.secondary_user),
        ruc=row.ruc,
        sol_user=row.sol_user,
        secondary_user=row.secondary_user,
        last_error_code=row.last_error_code,
        last_error_message=row.last_error_message,
        completed_at=row.completed_at,
    )


def get_onboarding(db: Session, *, tenant_id: str) -> OnboardingRead:
    return _status_from(db, tenant_id)


def _running_is_fresh(
    row: ConfigFiscalOnboarding,
    *,
    now: datetime,
    timeout_seconds: float,
    grace_seconds: float,
) -> bool:
    started_at = row.started_at
    if started_at is None:
        return False
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    return (now - started_at) < timedelta(seconds=timeout_seconds + grace_seconds)


def _set_row_fields(
    row: ConfigFiscalOnboarding,
    *,
    ruc: str,
    sol_user: str,
    status: str,
    now: datetime,
    secondary_user: str | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    completed_at: datetime | None = None,
) -> None:
    row.ruc = ruc
    row.sol_user = sol_user
    row.status = status
    row.secondary_user = secondary_user
    row.last_error_code = error_code
    row.last_error_message = error_message
    row.started_at = now
    row.completed_at = completed_at
    row.updated_at = now


def _fail(
    db: Session,
    *,
    tenant_id: str,
    ruc: str,
    sol_user: str,
    code: str,
    message: str,
    secrets: list[str],
) -> OnboardingError:
    """Persiste FAILED en una transacción limpia y devuelve el error estructurado."""
    clean_code = (code or "ONBOARDING_FAILED")[:64]
    clean_message = _sanitize(message, secrets)
    try:
        db.rollback()
    except Exception:
        pass
    now = utc_now()
    row = _get_row(db, tenant_id)
    if row is None:
        row = ConfigFiscalOnboarding(
            id=new_uuid(),
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            status="FAILED",
        )
        db.add(row)
    _set_row_fields(
        row,
        ruc=ruc,
        sol_user=sol_user,
        status="FAILED",
        now=now,
        secondary_user=None,
        error_code=clean_code,
        error_message=clean_message,
        completed_at=None,
    )
    db.flush()
    db.commit()
    return OnboardingError(clean_message, code=clean_code, status_code=400)


def _failure_status(code: str) -> int:
    if code in ("RUC_ALREADY_OWNED",):
        return 409
    if code in ("ONBOARDING_TIMEOUT",):
        return 504
    if code in ("ADAPTER_UNAVAILABLE", "COMPENSATION_FAILED", "METADATA_WRITE_FAILED"):
        return 502
    if code in ("INVALID_ONBOARDING_CONFIG", "INVALID_RUC", "INVALID_REQUEST"):
        return 400
    if code.startswith("AUTOMATION_") or code in (
        "ONBOARDING_AUTOMATION_FAILED",
        "ONBOARDING_IMPORT_FAILED",
        "SECONDARY_USER_FAILED",
        "CERTIFICATE_REQUEST_FAILED",
        "LOGIN_FAILED",
        "INVALID_PAYLOAD",
    ):
        return 502
    return 400


def _resolve_import_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, CertificateConflict):
        return "RUC_ALREADY_OWNED", "El RUC ya pertenece a otra empresa."
    if isinstance(exc, CertificateValidationError):
        return exc.code, str(exc)
    if isinstance(exc, CertificateAdapterUnavailable):
        return "ADAPTER_UNAVAILABLE", str(exc)
    if isinstance(exc, CertificateCompensationFailed):
        return "COMPENSATION_FAILED", str(exc)
    if isinstance(exc, CertificateMetadataWriteFailed):
        return "METADATA_WRITE_FAILED", str(exc)
    return "ONBOARDING_IMPORT_FAILED", str(exc) or "No se pudo importar el certificado."


@dataclass(frozen=True)
class OnboardingJob:
    tenant_id: str
    ruc: str
    sol_user: str
    secondary: SecondaryIdentity
    payload: dict[str, Any]
    timeout_seconds: float
    secrets: tuple[str, ...]


def _prepare_onboarding(
    db: Session,
    *,
    tenant_id: str,
    authenticated_email: str | None,
    ruc: str,
    sol_user: str,
    sol_password: str,
) -> tuple[OnboardingRead | None, OnboardingJob | None]:
    ruc = (ruc or "").strip()
    sol_user = (sol_user or "").strip()
    if len(ruc) != 11 or not ruc.isdigit():
        raise OnboardingError(
            "El RUC debe tener 11 dígitos.", code="INVALID_RUC", status_code=400
        )
    if not sol_user:
        raise OnboardingError(
            "El usuario SOL es obligatorio.", code="INVALID_REQUEST", status_code=400
        )
    if not isinstance(sol_password, str) or not sol_password.strip():
        raise OnboardingError(
            "La contraseña SOL es obligatoria.", code="INVALID_REQUEST", status_code=400
        )

    secrets = [sol_password]
    if get_certificate(db, tenant_id=tenant_id) is not None:
        return _status_from(db, tenant_id), None

    _lock_tenant(db, tenant_id)
    if get_certificate(db, tenant_id=tenant_id) is not None:
        db.commit()
        return _status_from(db, tenant_id), None

    now = utc_now()
    row = _get_row(db, tenant_id)
    timeout_seconds = onboarding_runner.resolve_timeout_seconds()
    grace_seconds = onboarding_runner.resolve_stale_grace_seconds()
    if row is not None and row.status == "RUNNING" and _running_is_fresh(
        row,
        now=now,
        timeout_seconds=timeout_seconds,
        grace_seconds=grace_seconds,
    ):
        db.commit()
        raise OnboardingError(
            "Ya hay una ejecución de onboarding en curso para este tenant.",
            code="ONBOARDING_IN_PROGRESS",
            status_code=409,
        )

    owner = db.scalar(
        select(ConfigSunatCertificate).where(ConfigSunatCertificate.ruc == ruc)
    )
    if owner is not None and owner.tenant_id != tenant_id:
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code="RUC_ALREADY_OWNED",
            message="El RUC ya pertenece a otra empresa.",
            secrets=secrets,
        )
        error.status_code = 409
        raise error

    try:
        secondary = load_secondary_identity(authenticated_email)
    except OnboardingError as exc:
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=exc.code,
            message=exc.message,
            secrets=secrets,
        )
        error.status_code = exc.status_code
        raise error from exc
    secrets.append(secondary.clave)

    if row is None:
        row = ConfigFiscalOnboarding(
            id=new_uuid(),
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            status="RUNNING",
        )
        db.add(row)
    _set_row_fields(
        row,
        ruc=ruc,
        sol_user=sol_user,
        status="RUNNING",
        now=now,
        secondary_user=None,
        error_code=None,
        error_message=None,
        completed_at=None,
    )
    db.flush()
    db.commit()
    payload = {
        "ruc": ruc,
        "sol_user": sol_user,
        "sol_password": sol_password,
        "secondary": {
            "tipo_doc": secondary.tipo_doc,
            "num_doc": secondary.num_doc,
            "nombres": secondary.nombres,
            "apellidos": secondary.apellidos,
            "email": secondary.email,
            "usuario": secondary.usuario,
            "clave": secondary.clave,
        },
    }
    return None, OnboardingJob(
        tenant_id=tenant_id,
        ruc=ruc,
        sol_user=sol_user,
        secondary=secondary,
        payload=payload,
        timeout_seconds=timeout_seconds,
        secrets=tuple(secrets),
    )


def _execute_onboarding(
    db: Session,
    job: OnboardingJob,
    *,
    runner: Callable[..., dict[str, Any]] | None = None,
    client: Any | None = None,
) -> OnboardingRead:
    tenant_id = job.tenant_id
    ruc = job.ruc
    sol_user = job.sol_user
    secondary = job.secondary
    secrets = list(job.secrets)
    runner_fn = runner or onboarding_runner.run_onboarding
    client_obj = client if client is not None else certificate_client
    try:
        result = runner_fn(
            job.payload,
            timeout_seconds=job.timeout_seconds,
            secrets=list(secrets),
        )
    except OnboardingRunnerTimeout as exc:
        code = "ONBOARDING_TIMEOUT"
        message = _sanitize(str(exc), secrets)
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=code,
            message=message,
            secrets=secrets,
        )
        error.status_code = 504
        raise error from exc
    except OnboardingRunnerError as exc:
        code = str(getattr(exc, "code", "ONBOARDING_AUTOMATION_FAILED"))
        message = _sanitize(str(exc), secrets)
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=code,
            message=message,
            secrets=secrets,
        )
        error.status_code = _failure_status(code)
        raise error from exc
    except Exception as exc:  # noqa: BLE001 - se sanea y registra FAILED
        code = "ONBOARDING_AUTOMATION_FAILED"
        message = _sanitize(str(exc), secrets)
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=code,
            message=message,
            secrets=secrets,
        )
        error.status_code = 502
        raise error from exc

    if not isinstance(result, dict) or result.get("status") == "failed":
        message = "La automatización devolvió un resultado inválido."
        if isinstance(result, dict) and result.get("error_message"):
            message = str(result.get("error_message"))
        code = "ONBOARDING_AUTOMATION_FAILED"
        if isinstance(result, dict) and result.get("error_code"):
            code = str(result.get("error_code"))
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=code,
            message=message,
            secrets=secrets,
        )
        error.status_code = _failure_status(code)
        raise error

    p12_base64 = result.get("p12_base64")
    if not isinstance(p12_base64, str) or not p12_base64:
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code="ONBOARDING_AUTOMATION_FAILED",
            message="La automatización no devolvió el certificado P12.",
            secrets=secrets,
        )
        error.status_code = 502
        raise error
    try:
        decoded = base64.b64decode(p12_base64, validate=True)
    except (binascii.Error, ValueError):
        decoded = b""
    if not decoded:
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code="ONBOARDING_AUTOMATION_FAILED",
            message="La automatización devolvió un certificado P12 inválido.",
            secrets=secrets,
        )
        error.status_code = 502
        raise error

    p12_password = result.get("p12_password") or secondary.clave
    if not isinstance(p12_password, str):
        p12_password = secondary.clave
    filename = result.get("filename") or f"certificado-{ruc}.p12"
    if not isinstance(filename, str):
        filename = f"certificado-{ruc}.p12"

    try:
        import_certificate(
            db,
            tenant_id=tenant_id,
            filename=filename,
            p12_base64=p12_base64,
            password=p12_password,
            ruc=ruc,
            sol_user=secondary.usuario,
            sol_password=secondary.clave,
            client=client_obj,
        )
        current = _get_row(db, tenant_id)
        if current is None:
            current = ConfigFiscalOnboarding(
                id=new_uuid(),
                tenant_id=tenant_id,
                ruc=ruc,
                sol_user=sol_user,
                status="RUNNING",
            )
            db.add(current)
        completed_at = utc_now()
        _set_row_fields(
            current,
            ruc=ruc,
            sol_user=sol_user,
            status="COMPLETED",
            now=completed_at,
            secondary_user=secondary.usuario,
            error_code=None,
            error_message=None,
            completed_at=completed_at,
        )
        db.flush()
        db.commit()
    except Exception as exc:  # noqa: BLE001 - se revierte y se registra FAILED
        code, message = _resolve_import_error(exc)
        error = _fail(
            db,
            tenant_id=tenant_id,
            ruc=ruc,
            sol_user=sol_user,
            code=code,
            message=message,
            secrets=secrets,
        )
        error.status_code = _failure_status(code)
        raise error from exc

    return _status_from(db, tenant_id)


def start_onboarding(
    db: Session,
    *,
    tenant_id: str,
    authenticated_email: str | None,
    ruc: str,
    sol_user: str,
    sol_password: str,
    runner: Callable[..., dict[str, Any]] | None = None,
    client: Any | None = None,
) -> OnboardingRead:
    status, job = _prepare_onboarding(
        db,
        tenant_id=tenant_id,
        authenticated_email=authenticated_email,
        ruc=ruc,
        sol_user=sol_user,
        sol_password=sol_password,
    )
    if job is None:
        assert status is not None
        return status
    return _execute_onboarding(db, job, runner=runner, client=client)


def _run_onboarding_job(
    session_factory: Callable[[], Session],
    job: OnboardingJob,
    *,
    runner: Callable[..., dict[str, Any]] | None = None,
    client: Any | None = None,
) -> None:
    with session_factory() as db:
        try:
            _execute_onboarding(db, job, runner=runner, client=client)
        except Exception:  # noqa: BLE001 - el estado FAILED ya quedó persistido
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass


def start_onboarding_async(
    db: Session,
    *,
    tenant_id: str,
    authenticated_email: str | None,
    ruc: str,
    sol_user: str,
    sol_password: str,
    session_factory: Callable[[], Session],
    runner: Callable[..., dict[str, Any]] | None = None,
    client: Any | None = None,
) -> OnboardingRead:
    """Persiste RUNNING y ejecuta la automatización en segundo plano."""
    status, job = _prepare_onboarding(
        db,
        tenant_id=tenant_id,
        authenticated_email=authenticated_email,
        ruc=ruc,
        sol_user=sol_user,
        sol_password=sol_password,
    )
    if job is None:
        assert status is not None
        return status
    thread = threading.Thread(
        target=_run_onboarding_job,
        args=(session_factory, job),
        kwargs={"runner": runner, "client": client},
        name=f"onboarding-{tenant_id}",
        daemon=True,
    )
    thread.start()
    return _status_from(db, tenant_id)
