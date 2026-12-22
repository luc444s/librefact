"""Gestión de credenciales de API SUNAT (API SUNAT > Gestión Credenciales).

Reutiliza la sesión guardada por ``automation login``. No modifica el login.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from playwright.sync_api import BrowserContext, Frame, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

MENU_URL = "https://e-menu.sunat.gob.pe/cl-ti-itmenu/MenuInternet.htm?pestana=*&agrupacion=*"
SEARCH_TERM = "api"
RESULT_TEXT = "Gestión Credenciales de API SUNAT"
RESULT_LI_ID = "nivel4_80_1_1_1_1"
APP_FRAME_PATH = "/app/tecnologiams/"
DEFAULT_NAME = "SYSTUTOR"
DEFAULT_URL = "https://facturacion.systutor.com"
GRE_LABEL = "GRE Emision de Comprobantes /v1/contribuyente/gem"
APP_URL_ENV = ("SUNAT_APP_URL", "LIBREFACT_PUBLIC_URL", "PUBLIC_APP_URL")
LOCAL_PORT_ENV = ("VITE_DEV_PORT", "APP_PORT", "VITE_PORT")
LOCAL_PORT_CANDIDATES = (5173, 4173, 8086, 8098)
APP_HTML_MARKERS = ("SYSTUTOR", "<div id=\"root\">")


class CredencialesApiError(RuntimeError):
    pass


def _serves_app(url: str, timeout: float = 1.5) -> bool:
    """True si la URL responde con el HTML de la app (no un puerto cualquiera)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status >= 400:
                return False
            html = response.read(4_096).decode("utf-8", "ignore")
    except (urllib.error.URLError, OSError):
        return False
    return any(marker in html for marker in APP_HTML_MARKERS)


def _local_port_candidates() -> list[int]:
    ports: list[int] = []
    for key in LOCAL_PORT_ENV:
        value = os.getenv(key, "").strip()
        if value.isdigit() and int(value) not in ports:
            ports.append(int(value))
    for port in LOCAL_PORT_CANDIDATES:
        if port not in ports:
            ports.append(port)
    return ports


def discover_app_url(explicit: str | None = None) -> str:
    """Resuelve la URL pública/origen que se registra en SUNAT.

    Prioridad: ``--url`` > SUNAT_APP_URL/LIBREFACT_PUBLIC_URL/PUBLIC_APP_URL
    > servidor local en ejecución (dev de Vite o app en Docker).
    """
    if explicit:
        return explicit.rstrip("/")
    for key in APP_URL_ENV:
        value = os.getenv(key, "").strip()
        if value:
            return value.rstrip("/")
    for port in _local_port_candidates():
        base = f"http://localhost:{port}"
        if _serves_app(base):
            return base
    raise CredencialesApiError(
        "No se pudo descubrir la URL de la aplicación. "
        "Pasa --url o define SUNAT_APP_URL (por ejemplo "
        "http://localhost:5173 o https://tudominio.com)."
    )


@dataclass(frozen=True)
class CredencialesApi:
    nombre: str
    url: str
    app_id: str
    clave: str

    @property
    def existentes(self) -> bool:
        return bool(self.app_id and self.clave)


def _abrir_formulario(page: Page, timeout_ms: int) -> Frame:
    page.goto(MENU_URL, wait_until="networkidle", timeout=timeout_ms)

    search = page.locator("#txtBusca")
    search.click()
    search.press_sequentially(SEARCH_TERM, delay=80)
    page.wait_for_timeout(1_500)

    result = page.locator(f"li#{RESULT_LI_ID}")
    if result.count() == 0:
        # Fallback por texto visible si SUNAT cambia el id del nodo.
        matches = page.get_by_text(RESULT_TEXT, exact=True)
        for index in range(matches.count()):
            element = matches.nth(index)
            if element.is_visible():
                result = element.locator("xpath=ancestor::li[1]")
                break
    if result.count() == 0:
        raise CredencialesApiError(
            f"No se encontró '{RESULT_TEXT}' en el buscador del menú SOL"
        )

    result.first.click()

    deadline = time.monotonic() + (timeout_ms / 1_000)
    while time.monotonic() < deadline:
        for frame in page.frames:
            if APP_FRAME_PATH in frame.url:
                try:
                    has_form = frame.locator("#txt-name-api").count() > 0
                except Exception:  # noqa: BLE001 - frame en transición
                    has_form = False
                if has_form:
                    return frame
        page.wait_for_timeout(500)

    raise CredencialesApiError("No se cargó el formulario de credenciales de API SUNAT")


def _check_gre(frame: Frame) -> None:
    try:
        frame.get_by_label(GRE_LABEL, exact=True).check()
        return
    except PlaywrightTimeoutError:
        pass
    # El checkbox de GRE tiene id="3" en el formulario actual.
    frame.locator("input[id='3']").check()


def _select_desktop(frame: Frame) -> None:
    try:
        frame.get_by_label("Desktop", exact=True).check()
        return
    except PlaywrightTimeoutError:
        pass
    frame.locator("input[name='alcance'][id='Desktop']").check()


def _input_value(frame: Frame, selector: str) -> str:
    locator = frame.locator(selector)
    if locator.count() == 0:
        return ""
    return locator.first.input_value().strip()


def leer_credenciales_api(frame: Frame) -> CredencialesApi:
    # En el formulario de registro aún no existen #id-api/#clave: aparecen
    # recién después de Guardar.
    return CredencialesApi(
        nombre=_input_value(frame, "#txt-name-api"),
        url=_input_value(frame, "#txt-name-url"),
        app_id=_input_value(frame, "#id-api"),
        clave=_input_value(frame, "#clave"),
    )


def rellenar_formulario(
    frame: Frame,
    *,
    nombre: str = DEFAULT_NAME,
    url: str = DEFAULT_URL,
) -> None:
    """Completa Nombre, URL, permiso GRE y alcance Desktop sin guardar."""
    frame.locator("#txt-name-api").fill(nombre)
    frame.locator("#txt-name-url").fill(url)
    _check_gre(frame)
    _select_desktop(frame)


def obtener_credenciales_api(
    page: Page,
    *,
    nombre: str = DEFAULT_NAME,
    url: str = DEFAULT_URL,
    timeout_ms: int = 60_000,
    dry_run: bool = False,
) -> CredencialesApi:
    """Devuelve las credenciales existentes o crea una nueva aplicación.

    Si el formulario ya trae ID y CLAVE, no vuelve a guardar: solo los devuelve.
    Con ``dry_run=True`` rellena el formulario pero nunca pulsa Guardar.
    """
    page.on("dialog", lambda dialog: dialog.accept())
    frame = _abrir_formulario(page, timeout_ms)
    page.wait_for_timeout(1_000)

    actuales = leer_credenciales_api(frame)
    if actuales.existentes:
        return actuales

    rellenar_formulario(frame, nombre=nombre, url=url)

    if dry_run:
        # El dry-run solo deja el formulario listo para inspección.
        return leer_credenciales_api(frame)

    frame.get_by_role("button", name="Guardar", exact=True).click()
    page.wait_for_timeout(3_000)

    deadline = time.monotonic() + (timeout_ms / 1_000)
    while time.monotonic() < deadline:
        actuales = leer_credenciales_api(frame)
        if actuales.existentes:
            return actuales
        page.wait_for_timeout(500)

    raise CredencialesApiError(
        "SUNAT no mostró ID/CLAVE después de guardar las credenciales"
    )


def abrir_credenciales_api(
    context: BrowserContext,
    *,
    nombre: str = DEFAULT_NAME,
    url: str = DEFAULT_URL,
    timeout_ms: int = 60_000,
    dry_run: bool = False,
) -> CredencialesApi:
    page = context.new_page()
    try:
        return obtener_credenciales_api(
            page,
            nombre=nombre,
            url=url,
            timeout_ms=timeout_ms,
            dry_run=dry_run,
        )
    finally:
        page.close()


__all__ = [
    "DEFAULT_NAME",
    "DEFAULT_URL",
    "CredencialesApi",
    "CredencialesApiError",
    "abrir_credenciales_api",
    "discover_app_url",
    "obtener_credenciales_api",
    "rellenar_formulario",
]
