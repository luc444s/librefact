#!/usr/bin/env python3
"""Preflight de solo lectura para el despliegue del onboarding fiscal."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (str(REPO_ROOT), str(REPO_ROOT / "vendor" / "systutor-core" / "src")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

SYNTHETIC_RUC = "00000000000"
PLACEHOLDER_EMAIL = "preflight@example.com"
NETWORK_TARGETS = (
    "https://e-menu.sunat.gob.pe/",
    "https://cdt.reniec.gob.pe/",
)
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
SENSITIVE_ENV_MARKERS = (
    "PASS",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "CLAVE",
    "DATABASE_URL",
)
URL_CREDENTIALS_RE = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s@]+@")

try:  # Los checks reportan FAIL si el runtime del repo no es importable.
    from plugins.configuracion.backend import (
        certificate_client,
        onboarding_runner,
        onboarding_services,
    )
except Exception:  # noqa: BLE001 - se reporta como fallo del check correspondiente
    certificate_client = None  # type: ignore[assignment]
    onboarding_runner = None  # type: ignore[assignment]
    onboarding_services = None  # type: ignore[assignment]

RUNTIME_PROBE = """
import os
import sys

try:
    from playwright.sync_api import sync_playwright
except Exception as exc:
    print(f"playwright import failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    sys.exit(2)

try:
    with sync_playwright() as playwright:
        executable = playwright.firefox.executable_path
except Exception as exc:
    print(f"firefox probe failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    sys.exit(3)

if not executable or not os.path.isfile(executable):
    print(f"firefox executable not found: {executable}", file=sys.stderr)
    sys.exit(4)

print("ok")
"""


def _secrets_from_env(extra: Iterable[str] = ()) -> list[str]:
    secrets: list[str] = []
    for raw in extra:
        value = str(raw or "").strip()
        if value:
            secrets.append(value)
            match = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:([^/\s@]+)@", value)
            if match:
                secrets.append(match.group(1))
    for key, value in os.environ.items():
        marker_key = key.upper()
        explicit = marker_key in {
            "LIBREFACT_ONBOARDING_SECONDARY_DNI",
            "LIBREFACT_ONBOARDING_SECONDARY_USER",
        }
        if explicit or any(marker in marker_key for marker in SENSITIVE_ENV_MARKERS):
            stripped = value.strip()
            if len(stripped) >= 3:
                secrets.append(stripped)
    return [item for item in sorted(set(secrets), key=len, reverse=True) if item]


def sanitize_detail(text: Any, extra_secrets: Iterable[str] = ()) -> str:
    value = "" if text is None else str(text)
    value = URL_CREDENTIALS_RE.sub(r"\g<scheme>***@", value)
    for secret in _secrets_from_env(extra_secrets):
        value = value.replace(secret, "***")
    value = value.replace("\r", " ").replace("\n", " ").strip()
    if len(value) > 500:
        value = value[:500] + "..."
    return value


def _check(name: str, ok: bool, detail: str, extra_secrets: Iterable[str] = ()) -> dict:
    return {
        "name": name,
        "ok": bool(ok),
        "detail": sanitize_detail(detail, extra_secrets),
    }


def check_config() -> dict:
    if onboarding_services is None:
        return _check("config", False, "No se pudo importar onboarding_services.")
    try:
        onboarding_services.load_secondary_identity(PLACEHOLDER_EMAIL)
    except Exception as exc:  # noqa: BLE001 - solo se reporta el mensaje seguro
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        return _check("config", False, f"Configuración de onboarding inválida: {message}")
    return _check("config", True, "Identidad secundaria válida.")


def _runtime_env() -> dict[str, str]:
    allowed = CHILD_ENV_ALLOWLIST
    if onboarding_runner is not None:
        allowed = getattr(onboarding_runner, "CHILD_ENV_ALLOWLIST", allowed)
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PYTHONUNBUFFERED"] = "1"
    return env


def check_automation_runtime(timeout: float = 10.0) -> dict:
    if onboarding_runner is None:
        return _check("automation-runtime", False, "No se pudo importar onboarding_runner.")
    try:
        python = onboarding_runner.resolve_automation_python()
    except Exception as exc:  # noqa: BLE001
        return _check(
            "automation-runtime",
            False,
            f"No se pudo resolver el intérprete de automatización: {type(exc).__name__}",
        )
    try:
        completed = subprocess.run(
            [python, "-c", RUNTIME_PROBE],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_runtime_env(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _check(
            "automation-runtime",
            False,
            "La verificación del runtime de automatización excedió el timeout.",
        )
    except OSError as exc:
        return _check(
            "automation-runtime",
            False,
            f"No se pudo ejecutar el intérprete de automatización: {exc}",
        )
    if completed.returncode != 0:
        output = (completed.stderr or completed.stdout or "").strip()
        detail = "Playwright/Firefox no disponibles en el intérprete de automatización."
        if output:
            detail = f"{detail} {output}"
        return _check("automation-runtime", False, detail)
    return _check(
        "automation-runtime",
        True,
        "Playwright importable y ejecutable de Firefox presente.",
    )


def check_adapter() -> dict:
    if certificate_client is None:
        return _check("adapter", False, "No se pudo importar certificate_client.")
    try:
        certificate_client.get_certificate(SYNTHETIC_RUC)
    except Exception as exc:  # noqa: BLE001 - disponible=False ante cualquier fallo
        message = str(exc) or type(exc).__name__
        return _check("adapter", False, f"Adaptador no disponible: {message}")
    return _check("adapter", True, "Adaptador respondió para el RUC sintético.")


def _resolve_database_url() -> str:
    for name in ("SYSTUTOR_DATABASE_URL", "LIBREFACT_DATABASE_URL"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def database_has_onboarding_table(url: str) -> bool:
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.engine import make_url

    backend = make_url(url).get_backend_name()
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                if backend == "postgresql":
                    connection.execute(text("SET TRANSACTION READ ONLY"))
                    found = connection.execute(
                        text("SELECT to_regclass('public.cfg_fiscal_onboarding')")
                    ).scalar()
                    return found is not None
                if backend == "sqlite":
                    connection.execute(text("PRAGMA query_only = ON"))
                return inspect(connection).has_table("cfg_fiscal_onboarding")
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def check_database(
    probe: Callable[[str], bool] | None = None,
) -> dict:
    url = _resolve_database_url()
    if not url:
        return _check(
            "database",
            False,
            "Falta configuración de base de datos (SYSTUTOR_DATABASE_URL o LIBREFACT_DATABASE_URL).",
        )
    probe_fn = probe or database_has_onboarding_table
    try:
        exists = bool(probe_fn(url))
    except Exception as exc:  # noqa: BLE001 - nunca exponer URL ni credenciales
        return _check(
            "database",
            False,
            f"No se pudo verificar la base de datos: {type(exc).__name__}: {exc}",
            extra_secrets=(url,),
        )
    if not exists:
        return _check(
            "database",
            False,
            "Migración 0010 no aplicada: falta la tabla cfg_fiscal_onboarding.",
            extra_secrets=(url,),
        )
    return _check(
        "database",
        True,
        "Tabla cfg_fiscal_onboarding presente (migración 0010 aplicada).",
        extra_secrets=(url,),
    )


def _http_get_status(url: str, timeout: float) -> int:
    import httpx

    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        response = client.get(url)
        return response.status_code


def check_network(
    timeout: float = 10.0,
    get_status: Callable[[str, float], int] | None = None,
) -> dict:
    getter = get_status or _http_get_status
    results: list[str] = []
    failures: list[str] = []
    for target in NETWORK_TARGETS:
        host = target.split("://", 1)[-1].rstrip("/")
        try:
            status = int(getter(target, timeout))
        except Exception as exc:  # noqa: BLE001 - DNS/TLS/timeout = fallo
            failures.append(f"{host}: {type(exc).__name__}")
        else:
            results.append(f"{host}: HTTP {status}")
    if failures:
        detail = "Sin salida HTTPS: " + "; ".join(failures)
        if results:
            detail += " | alcanzables: " + "; ".join(results)
        return _check("network", False, detail)
    return _check("network", True, "Salida HTTPS OK: " + "; ".join(results))


def run_checks(*, skip_network: bool = False, timeout: float = 10.0) -> list[dict]:
    checks = [
        check_config(),
        check_automation_runtime(timeout=timeout),
        check_adapter(),
        check_database(),
    ]
    if not skip_network:
        checks.append(check_network(timeout=timeout))
    return [
        _check(item["name"], item["ok"], item["detail"]) for item in checks
    ]


def _positive_timeout(value: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("--timeout debe ser un número positivo") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("--timeout debe ser un número positivo")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Preflight de solo lectura para el despliegue del onboarding fiscal. "
            "No autentica en SUNAT ni modifica datos."
        )
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emite la lista de checks como JSON.",
    )
    parser.add_argument(
        "--skip-network",
        action="store_true",
        help="Omite los checks de conectividad HTTPS hacia SUNAT y Reniec.",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=10.0,
        help="Timeout en segundos para checks de runtime/red (default: 10).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    checks = run_checks(skip_network=args.skip_network, timeout=args.timeout)
    if args.json:
        print(json.dumps(checks, ensure_ascii=False, indent=2))
    else:
        for item in checks:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"{status} {item['name']}: {item['detail']}")
    return 0 if all(item["ok"] for item in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
