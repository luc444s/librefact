"""Modo no interactivo de onboarding fiscal multi-usuario.

Recibe un payload JSON por ``stdin`` y escribe el resultado en un archivo
temporal privado pasado por parámetro (``--result``). Cada ejecución trabaja
únicamente dentro de su propio directorio temporal ``0700``; no lee ni escribe
``automation/.env``, ``automation/state/**`` ni ``secrets/sunat/**``.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, quote_plus

TIPO_DOC_DNI = "1"
CLAVE_RE = re.compile(r"^[A-Za-z0-9+\-_,@*]+$")
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(sol_password|password|pass|clave)(\s*[=:]\s*)(\S+)"
)
MAX_ERROR_MESSAGE = 1_000


class OnboardingPayloadError(ValueError):
    """El payload de onboarding recibido por stdin no es válido."""


class OnboardingAutomationError(RuntimeError):
    def __init__(self, message: str, *, code: str = "ONBOARDING_FAILED") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SecondaryPayload:
    tipo_doc: str
    num_doc: str
    nombres: str
    apellidos: str
    email: str
    usuario: str
    clave: str = ""

    def __repr__(self) -> str:  # no exponer la clave en logs/tracebacks
        return (
            f"SecondaryPayload(tipo_doc={self.tipo_doc!r}, num_doc={self.num_doc!r}, "
            f"nombres={self.nombres!r}, apellidos={self.apellidos!r}, "
            f"email={self.email!r}, usuario={self.usuario!r}, clave='***')"
        )


@dataclass(frozen=True)
class OnboardingPayload:
    ruc: str
    sol_user: str
    sol_password: str
    secondary: SecondaryPayload

    def __repr__(self) -> str:
        return (
            f"OnboardingPayload(ruc={self.ruc!r}, sol_user={self.sol_user!r}, "
            f"sol_password='***', secondary={self.secondary!r})"
        )

    def secrets(self) -> list[str]:
        return [value for value in (self.sol_password, self.secondary.clave) if value]


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OnboardingPayloadError(f"El campo '{field}' es obligatorio.")
    return value.strip()


def _required_secret(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise OnboardingPayloadError(f"El campo '{field}' es obligatorio.")
    return value


def parse_payload(data: Any) -> OnboardingPayload:
    """Valida el JSON de entrada sin exponer sus valores secretos."""
    if not isinstance(data, dict):
        raise OnboardingPayloadError("El payload de onboarding debe ser un objeto JSON.")

    ruc = _required_text(data.get("ruc"), "ruc")
    if len(ruc) != 11 or not ruc.isdigit():
        raise OnboardingPayloadError("El RUC debe tener 11 dígitos.")
    sol_user = _required_text(data.get("sol_user"), "sol_user")
    sol_password = _required_secret(data.get("sol_password"), "sol_password")

    raw_secondary = data.get("secondary")
    if not isinstance(raw_secondary, dict):
        raise OnboardingPayloadError("Falta el objeto 'secondary' con el usuario secundario.")

    tipo_doc = raw_secondary.get("tipo_doc")
    if tipo_doc is None or (isinstance(tipo_doc, str) and not tipo_doc.strip()):
        tipo_doc = TIPO_DOC_DNI
    if not isinstance(tipo_doc, str):
        raise OnboardingPayloadError("El campo 'secondary.tipo_doc' es inválido.")
    tipo_doc = tipo_doc.strip()

    num_doc = _required_text(raw_secondary.get("num_doc"), "secondary.num_doc")
    nombres = str(raw_secondary.get("nombres") or "").strip()
    apellidos = str(raw_secondary.get("apellidos") or "").strip()
    if tipo_doc != TIPO_DOC_DNI and not (nombres and apellidos):
        raise OnboardingPayloadError(
            "Para documentos distintos a DNI se requieren nombres y apellidos."
        )
    email = str(raw_secondary.get("email") or "").strip()
    usuario = _required_text(raw_secondary.get("usuario"), "secondary.usuario")
    if len(usuario) != 8:
        raise OnboardingPayloadError(
            "El usuario secundario debe tener exactamente 8 caracteres."
        )
    clave = _required_secret(raw_secondary.get("clave"), "secondary.clave")
    if not 8 <= len(clave) <= 12:
        raise OnboardingPayloadError(
            "La clave del usuario secundario debe tener entre 8 y 12 caracteres."
        )
    if not CLAVE_RE.fullmatch(clave):
        raise OnboardingPayloadError(
            "La clave del usuario secundario contiene caracteres no admitidos por SUNAT."
        )

    return OnboardingPayload(
        ruc=ruc,
        sol_user=sol_user,
        sol_password=sol_password,
        secondary=SecondaryPayload(
            tipo_doc=tipo_doc,
            num_doc=num_doc,
            nombres=nombres,
            apellidos=apellidos,
            email=email,
            usuario=usuario,
            clave=clave,
        ),
    )


def sanitize_text(text: str | None, secrets: list[str] | tuple[str, ...] = ()) -> str:
    """Redacta secretos conocidos y asignaciones de contraseña en un mensaje."""
    message = "" if text is None else str(text)
    for secret in sorted(
        {str(item) for item in secrets if isinstance(item, str) and item},
        key=len,
        reverse=True,
    ):
        variants = {secret, quote(secret, safe=""), quote_plus(secret)}
        for variant in variants:
            if variant:
                message = message.replace(variant, "***")
    message = SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}***", message)
    message = message.replace("\r", " ").replace("\n", " ").strip()
    if len(message) > MAX_ERROR_MESSAGE:
        message = message[:MAX_ERROR_MESSAGE] + "…"
    return message


def _extract_raw_secrets(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return []
    values: list[str] = []
    for value in (data.get("sol_password"),):
        if isinstance(value, str) and value:
            values.append(value)
    secondary = data.get("secondary")
    if isinstance(secondary, dict):
        clave = secondary.get("clave")
        if isinstance(clave, str) and clave:
            values.append(clave)
    return values


def write_result(result_path: Path, result: dict[str, Any]) -> None:
    """Escribe el JSON de resultado con permisos privados ``0600``."""
    result_path = Path(result_path)
    result_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = json.dumps(result, ensure_ascii=False).encode("utf-8")
    fd = os.open(result_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    os.chmod(result_path, 0o600)


def _ejecutar_navegador(
    payload: OnboardingPayload,
    *,
    workdir: Path,
    timeout_ms: int,
) -> dict[str, Any]:
    """Flujo Playwright aislado: login, usuario secundario y CDT."""
    from playwright.sync_api import sync_playwright

    from .buzon import buscar_enlace_cdt_en_buzon
    from .iniciar_sesion import iniciar_sesion
    from .solicitar_certificado import (
        CertificadoError,
        CertificadoPendienteError,
        descargar_y_guardar,
        enviar_solicitud,
        extraer_enlace,
        preparar_solicitud,
    )
    from .usuario_secundario import UsuarioSecundario, provisionar_usuario_secundario

    workdir = Path(workdir)
    os.chmod(workdir, 0o700)
    profile_dir = workdir / "browser-profile"
    profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path = workdir / "sunat-session.json"
    store_root = workdir / "store"
    store_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    secondary = payload.secondary
    datos = UsuarioSecundario(
        tipo_doc=secondary.tipo_doc,
        num_doc=secondary.num_doc,
        nombres=secondary.nombres,
        apellidos=secondary.apellidos,
        email=secondary.email,
        usuario=secondary.usuario,
        clave=secondary.clave,
    )
    credenciales = (payload.ruc, payload.sol_user, payload.sol_password)

    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=True)
        context = browser.new_context(locale="es-PE", accept_downloads=True)
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())
        try:
            try:
                ok = iniciar_sesion(
                    page,
                    ruc=payload.ruc,
                    usuario=payload.sol_user,
                    clave=payload.sol_password,
                    timeout_ms=timeout_ms,
                )
            except Exception as exc:  # noqa: BLE001 - error saneado aguas arriba
                raise OnboardingAutomationError(
                    sanitize_text(str(exc), payload.secrets()), code="LOGIN_FAILED"
                ) from exc
            if not ok:
                raise OnboardingAutomationError(
                    "No se pudo iniciar sesión en SUNAT.", code="LOGIN_FAILED"
                )
            context.storage_state(path=str(state_path))
            try:
                os.chmod(state_path, 0o600)
            except OSError:
                pass

            try:
                provisionar_usuario_secundario(
                    page,
                    timeout_ms=timeout_ms,
                    guardar=True,
                    datos=datos,
                    credenciales=credenciales,
                )
            except Exception as exc:  # noqa: BLE001
                raise OnboardingAutomationError(
                    sanitize_text(str(exc), payload.secrets()),
                    code="SECONDARY_USER_FAILED",
                ) from exc

            try:
                def _descargar(enlace: str) -> dict[str, str]:
                    guardado = descargar_y_guardar(
                        context,
                        enlace,
                        password=secondary.clave,
                        ruc=payload.ruc,
                        sol_user=secondary.usuario,
                        sol_password=secondary.clave,
                        store_root=store_root,
                        timeout_ms=timeout_ms,
                    )
                    return Path(guardado["p12"]).read_bytes()

                # Si una solicitud anterior ya quedó emitida, reutiliza el
                # enlace del Buzón y evita crear una solicitud duplicada.
                p12_bytes: bytes | None = None
                try:
                    enlace_previo = buscar_enlace_cdt_en_buzon(
                        page,
                        timeout_ms=min(timeout_ms, 30_000),
                        credenciales=credenciales,
                    )
                    if enlace_previo:
                        try:
                            p12_bytes = _descargar(enlace_previo)
                        except Exception:  # noqa: BLE001 - enlace vencido/usado
                            p12_bytes = None
                except Exception:  # noqa: BLE001 - seguir con solicitud nueva
                    p12_bytes = None

                if p12_bytes is None:
                    try:
                        _, _ = preparar_solicitud(
                            page,
                            timeout_ms=timeout_ms,
                            aceptar=True,
                            credenciales=credenciales,
                        )
                        frame = next(
                            f for f in page.frames if "SolicitudCDT" in f.url
                        )
                        _, respuesta = enviar_solicitud(
                            page, frame, timeout_ms=timeout_ms
                        )
                        enlace = extraer_enlace(respuesta)
                    except CertificadoPendienteError as pendiente:
                        enlace = pendiente.enlace
                    if not enlace:
                        enlace = buscar_enlace_cdt_en_buzon(
                            page,
                            timeout_ms=min(timeout_ms, 30_000),
                            credenciales=credenciales,
                        )
                    if not enlace:
                        raise CertificadoError(
                            "SUNAT no devolvió el enlace de descarga del CDT"
                        )
                    p12_bytes = _descargar(enlace)
            except Exception as exc:  # noqa: BLE001
                raise OnboardingAutomationError(
                    sanitize_text(str(exc), payload.secrets()),
                    code="CERTIFICATE_REQUEST_FAILED",
                ) from exc

            return {
                "ruc": payload.ruc,
                "secondary_user": secondary.usuario,
                "p12_base64": base64.b64encode(p12_bytes).decode("ascii"),
                "p12_password": secondary.clave,
                "filename": f"certificado-{payload.ruc}.p12",
            }
        finally:
            try:
                context.close()
            finally:
                browser.close()


def run_protocol(
    *,
    result_path: str | Path,
    workdir: str | Path | None = None,
    timeout_ms: int = 60_000,
    stdin: Any | None = None,
    flow: Callable[..., dict[str, Any]] | None = None,
) -> int:
    """Ejecuta el protocolo stdin -> JSON temporal y devuelve código de salida."""
    result_file = Path(result_path).expanduser().resolve()
    created_workdir = False
    if workdir is None:
        work_root = Path(tempfile.mkdtemp(prefix="librefact-onboarding-"))
        created_workdir = True
    else:
        work_root = Path(workdir).expanduser().resolve()
        work_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(work_root, 0o700)

    stream = stdin if stdin is not None else sys.stdin
    try:
        raw = stream.read()
        data: Any = None
        try:
            data = json.loads(raw)
            payload = parse_payload(data)
        except Exception as exc:  # noqa: BLE001 - se reporta en el resultado
            code = (
                "INVALID_PAYLOAD"
                if isinstance(exc, (json.JSONDecodeError, OnboardingPayloadError))
                else getattr(exc, "code", "INVALID_PAYLOAD")
            )
            message = sanitize_text(str(exc), _extract_raw_secrets(data))
            write_result(
                result_file,
                {
                    "status": "failed",
                    "error_code": code,
                    "error_message": message,
                },
            )
            return 1

        secrets = payload.secrets()
        flow_fn = flow or _ejecutar_navegador
        try:
            result = flow_fn(payload, workdir=work_root, timeout_ms=timeout_ms)
            if not isinstance(result, dict):
                raise OnboardingAutomationError("La automatización devolvió un resultado inválido.")
            normalized = dict(result)
            normalized["status"] = "completed"
            write_result(result_file, normalized)
            return 0
        except Exception as exc:  # noqa: BLE001 - se reporta saneado
            code = str(getattr(exc, "code", "ONBOARDING_FAILED"))
            message = sanitize_text(str(exc), secrets)
            write_result(
                result_file,
                {
                    "status": "failed",
                    "error_code": code,
                    "error_message": message,
                },
            )
            print(f"Error: {message}", file=sys.stderr)
            return 1
    finally:
        if created_workdir:
            shutil.rmtree(work_root, ignore_errors=True)


def main(
    argv: list[str] | None = None,
    *,
    stdin: Any | None = None,
    flow: Callable[..., dict[str, Any]] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="automation onboarding",
        description="Onboarding fiscal no interactivo (payload JSON por stdin)",
    )
    parser.add_argument("--result", required=True, help="Archivo JSON de resultado")
    parser.add_argument("--workdir", default=None, help="Directorio temporal privado")
    parser.add_argument("--timeout", type=int, default=60_000, help="Timeout en ms")
    args = parser.parse_args(argv)
    return run_protocol(
        result_path=args.result,
        workdir=args.workdir,
        timeout_ms=args.timeout,
        stdin=stdin,
        flow=flow,
    )


if __name__ == "__main__":
    raise SystemExit(main())
