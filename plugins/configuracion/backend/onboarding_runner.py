from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
VENV_AUTOMATION_PYTHON = REPO_ROOT / "automation" / ".venv" / "bin" / "python"
DEFAULT_TIMEOUT_SECONDS = 300.0
DEFAULT_STALE_GRACE_SECONDS = 60.0
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(sol_password|password|pass|clave)(\s*[=:]\s*)(\S+)"
)
MAX_ERROR_MESSAGE = 1_000
CHILD_ENV_ALLOWLIST = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "PLAYWRIGHT_BROWSERS_PATH",
    "DISPLAY",
    "XDG_RUNTIME_DIR",
    "FONTCONFIG_PATH",
    "FONTCONFIG_FILE",
    "PYTHONPATH",
    "PYTHONIOENCODING",
    "SSL_CERT_FILE",
    "REQUESTS_CA_BUNDLE",
)


class OnboardingRunnerError(Exception):
    code = "ONBOARDING_AUTOMATION_FAILED"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class OnboardingRunnerTimeout(OnboardingRunnerError):
    code = "ONBOARDING_TIMEOUT"


def _positive_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def resolve_timeout_seconds(explicit: float | None = None) -> float:
    if explicit is not None:
        return explicit if explicit > 0 else DEFAULT_TIMEOUT_SECONDS
    return _positive_float("LIBREFACT_ONBOARDING_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)


def resolve_stale_grace_seconds() -> float:
    return _positive_float(
        "LIBREFACT_ONBOARDING_STALE_GRACE_SECONDS", DEFAULT_STALE_GRACE_SECONDS
    )


def resolve_automation_python() -> str:
    configured = os.getenv("LIBREFACT_AUTOMATION_PYTHON", "").strip()
    if configured:
        return configured
    if VENV_AUTOMATION_PYTHON.is_file():
        return str(VENV_AUTOMATION_PYTHON)
    return sys.executable


def sanitize_error_message(
    message: str | None, secrets: Iterable[str] = ()
) -> str:
    text = "" if message is None else str(message)
    for secret in sorted(
        {str(item) for item in secrets if isinstance(item, str) and item},
        key=len,
        reverse=True,
    ):
        text = text.replace(secret, "***")
    text = SECRET_ASSIGNMENT_RE.sub(
        lambda match: f"{match.group(1)}{match.group(2)}***", text
    )
    text = text.replace("\r", " ").replace("\n", " ").strip()
    if len(text) > MAX_ERROR_MESSAGE:
        text = text[:MAX_ERROR_MESSAGE] + "…"
    return text


def _payload_secrets(payload: dict[str, Any]) -> list[str]:
    values: list[str] = []
    sol_password = payload.get("sol_password")
    if isinstance(sol_password, str) and sol_password:
        values.append(sol_password)
    secondary = payload.get("secondary")
    if isinstance(secondary, dict):
        clave = secondary.get("clave")
        if isinstance(clave, str) and clave:
            values.append(clave)
    return values


def _child_environment() -> dict[str, str]:
    env = {
        key: os.environ[key]
        for key in CHILD_ENV_ALLOWLIST
        if key in os.environ
    }
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _kill_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            process.kill()
        except ProcessLookupError:
            pass
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass


def run_onboarding(
    payload: dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    secrets: Iterable[str] = (),
) -> dict[str, Any]:
    """Ejecuta la automatización aislada y devuelve el resultado del archivo privado."""
    timeout = resolve_timeout_seconds(timeout_seconds)
    python = resolve_automation_python()
    all_secrets = [*secrets, *_payload_secrets(payload)]
    workdir = Path(tempfile.mkdtemp(prefix="librefact-onboarding-"))
    os.chmod(workdir, 0o700)
    result_path = workdir / "result.json"

    try:
        command = [
            python,
            "-m",
            "automation",
            "onboarding",
            "--result",
            str(result_path),
            "--workdir",
            str(workdir),
        ]
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(REPO_ROOT),
                env=_child_environment(),
                start_new_session=True,
            )
            stdout, stderr = process.communicate(
                input=json.dumps(payload, ensure_ascii=False), timeout=timeout
            )
            completed = SimpleNamespace(
                returncode=process.returncode, stdout=stdout, stderr=stderr
            )
        except subprocess.TimeoutExpired as exc:
            _kill_process_group(process)
            raise OnboardingRunnerTimeout(
                "La automatización de onboarding excedió el tiempo máximo."
            ) from exc
        except OSError as exc:
            raise OnboardingRunnerError(
                sanitize_error_message(
                    f"No se pudo iniciar la automatización: {exc}", all_secrets
                )
            ) from exc

        result: dict[str, Any] | None = None
        if result_path.is_file():
            try:
                loaded = json.loads(result_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    result = loaded
            except (OSError, ValueError):
                result = None

        if result is not None and result.get("status") == "failed":
            raise OnboardingRunnerError(
                sanitize_error_message(
                    str(result.get("error_message") or "La automatización falló."),
                    all_secrets,
                ),
                code=str(result.get("error_code") or "ONBOARDING_AUTOMATION_FAILED"),
            )

        if completed.returncode != 0:
            detail = ""
            if result is not None:
                detail = str(result.get("error_message") or "")
            if not detail:
                detail = completed.stderr or completed.stdout or ""
            raise OnboardingRunnerError(
                sanitize_error_message(
                    detail or "La automatización de onboarding falló.", all_secrets
                ),
                code=str(
                    (result or {}).get("error_code") or "ONBOARDING_AUTOMATION_FAILED"
                ),
            )

        if result is None:
            raise OnboardingRunnerError(
                "La automatización no produjo un resultado válido."
            )
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
