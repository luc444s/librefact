"""Inicio de sesión automatizado en SUNAT Operaciones en Línea.

Uso directo:
    python automation/iniciar_sesion.py

Uso como CLI:
    python -m automation login

Las credenciales se leen de variables de entorno o se piden por consola.
Nunca se escriben en el código ni en los logs.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

LOGIN_URL = "https://e-menu.sunat.gob.pe/"
ERROR_TEXT = "Falla en la autenticación"

STATE_DIR = Path(__file__).resolve().parent / "state"
DEFAULT_STATE = STATE_DIR / "sunat.json"
ENV_FILE = Path(__file__).resolve().parent / ".env"

_ALIASES = {
    "SUNAT_RUC": ("RUC",),
    "SUNAT_USUARIO": ("USUARIO", "SOL_USER"),
    "SUNAT_CLAVE": ("PASS", "CLAVE", "PASSWORD"),
}

_ENV_MAP = {
    "RUC": "SUNAT_RUC",
    "USER": "SUNAT_USUARIO",
    "PASS": "SUNAT_CLAVE",
}


def _load_env() -> None:
    """Carga automation/.env y mapea RUC/USER/PASS a las variables del CLI."""
    if not ENV_FILE.is_file():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key:
            continue
        # Las claves cortas del .env deben ganar sobre variables genéricas
        # del sistema (por ejemplo, USER=lucas).
        target = _ENV_MAP.get(key)
        if target:
            os.environ[target] = value
        elif key.startswith(("SUNAT_", "TUTOBOT_")):
            os.environ.setdefault(key, value)


def _credential(
    name: str,
    *,
    secret: bool = False,
    prompt_label: str | None = None,
) -> str:
    values = [name, *_ALIASES.get(name, ())]
    for key in values:
        value = os.getenv(key, "").strip()
        if value:
            return value
    label = prompt_label or name
    prompt = f"{label}: "
    return getpass.getpass(prompt) if secret else input(prompt).strip()


def _fill(page: Page, role_name: str, value: str) -> None:
    """Rellena un campo por su nombre accesible, con fallbacks."""
    candidates = [
        page.get_by_role("textbox", name=role_name),
        page.get_by_label(role_name, exact=True),
    ]
    if role_name == "Contraseña":
        candidates.append(page.locator("input[type='password']"))

    for locator in candidates:
        try:
            locator.first.fill(value, timeout=3_000)
            return
        except PlaywrightTimeoutError:
            continue

    # Último recurso: posición del campo en el formulario de SUNAT.
    # 0=DNI, 1=RUC, 2=Usuario, 3=Contraseña.
    positions = {"RUC": 1, "Usuario": 2, "Contraseña": 3}
    page.locator("input").nth(positions[role_name]).fill(value)


def _is_menu_url(url: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.netloc.endswith("e-menu.sunat.gob.pe")
        and "/cl-ti-itmenu" in parsed.path
    )


def iniciar_sesion(
    page: Page,
    *,
    ruc: str,
    usuario: str,
    clave: str,
    timeout_ms: int = 45_000,
) -> bool:
    page.goto(LOGIN_URL, wait_until="networkidle", timeout=timeout_ms)

    # El formulario permite RUC o DNI; forzamos RUC.
    try:
        page.get_by_role("button", name="RUC", exact=True).click(timeout=5_000)
    except PlaywrightTimeoutError:
        pass

    _fill(page, "RUC", ruc)
    _fill(page, "Usuario", usuario)
    _fill(page, "Contraseña", clave)

    page.get_by_role("button", name="Iniciar sesión").click()

    deadline = time.monotonic() + (timeout_ms / 1_000)
    error_locator = page.get_by_text(ERROR_TEXT, exact=False)
    while time.monotonic() < deadline:
        if _is_menu_url(page.url):
            return True
        if error_locator.count():
            return False
        page.wait_for_timeout(500)

    return _is_menu_url(page.url)


def ejecutar_login(
    *,
    headless: bool = True,
    keep_open: bool = False,
    state: str | Path = DEFAULT_STATE,
    timeout_ms: int = 45_000,
    dry_run: bool = False,
    ruc: str | None = None,
    usuario: str | None = None,
    clave: str | None = None,
    browser_name: str = "firefox",
) -> int:
    state_path = Path(state).expanduser().resolve()
    _load_env()

    if not dry_run:
        ruc = (ruc or _credential("SUNAT_RUC", prompt_label="RUC")).strip()
        usuario = (usuario or _credential("SUNAT_USUARIO", prompt_label="Usuario SOL")).strip()
        clave = clave or _credential("SUNAT_CLAVE", secret=True, prompt_label="Contraseña SOL")
        if not ruc or not usuario or not clave:
            print("RUC, usuario y contraseña son obligatorios.", file=sys.stderr)
            return 2

    with sync_playwright() as playwright:
        browser_type = getattr(playwright, browser_name)
        browser = browser_type.launch(headless=headless)
        context = browser.new_context(locale="es-PE")
        page = context.new_page()

        if dry_run:
            page.goto(LOGIN_URL, wait_until="networkidle", timeout=timeout_ms)
            print(f"Dry-run OK: {page.title()} -> {page.url}")
            browser.close()
            return 0

        try:
            ok = iniciar_sesion(
                page,
                ruc=ruc,
                usuario=usuario,
                clave=clave,
                timeout_ms=timeout_ms,
            )
        except Exception as exc:  # noqa: BLE001 - reportar el error real al usuario
            print(f"Error durante el login: {exc}", file=sys.stderr)
            browser.close()
            return 1

        if not ok:
            print("Login fallido: SUNAT rechazó el RUC, usuario o clave.", file=sys.stderr)
            browser.close()
            return 2

        STATE_DIR.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(state_path))
        print(f"Login correcto. Sesión guardada en: {state_path}")
        print(f"URL actual: {page.url}")

        if keep_open and not headless:
            input("Presiona Enter para cerrar el navegador...")

        browser.close()

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Login automatizado en SUNAT SOL")
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--keep-open",
        action="store_true",
        help="Dejar el navegador abierto hasta presionar Enter",
    )
    parser.add_argument(
        "--state",
        default=str(DEFAULT_STATE),
        help="Ruta donde guardar la sesión (cookies/localStorage)",
    )
    parser.add_argument("--timeout", type=int, default=45_000, help="Timeout en ms")
    parser.add_argument("--ruc", help="RUC (si se omite, se pide por consola)")
    parser.add_argument("--usuario", help="Usuario SOL (si se omite, se pide por consola)")
    parser.add_argument(
        "--browser",
        choices=("firefox", "chromium"),
        default="firefox",
        help="Navegador de Playwright (por defecto firefox)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo abrir la página de login y verificar Playwright",
    )
    args = parser.parse_args(argv)

    return ejecutar_login(
        headless=not args.headed,
        keep_open=args.keep_open,
        state=args.state,
        timeout_ms=args.timeout,
        dry_run=args.dry_run,
        ruc=args.ruc,
        usuario=args.usuario,
        browser_name=args.browser,
    )


if __name__ == "__main__":
    raise SystemExit(main())
