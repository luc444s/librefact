"""Recupera un enlace CDT ya emitido desde el Buzón de SUNAT.

Cuando una solicitud CDT ya fue enviada pero la descarga del certificado falló
(por ejemplo, por un corte de red o un enlace mal extraído), reintentar el
onboarding no debe crear otra solicitud: el enlace vigente espera en el Buzón
de Mensajes de SUNAT. Este módulo lo busca y lo devuelve para continuar en la
etapa de descarga.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING

from .enlaces import extraer_enlace
from .usuario_secundario import _asegurar_menu

if TYPE_CHECKING:
    from playwright.sync_api import Page

BUZON_MENSAJES_RE = re.compile(r"Buz[oó]n\s+Mensajes", re.IGNORECASE)
MENSAJE_CDT_RE = re.compile(
    r"Emisi[oó]n de Certificado Digital Tributario", re.IGNORECASE
)


def _paginas(page: Page) -> list[Page]:
    try:
        pages = list(page.context.pages)
    except Exception:  # noqa: BLE001 - contexto de prueba sin pages
        return [page]
    return pages or [page]


def buscar_enlace_en_pagina(page: Page) -> str | None:
    """Busca un enlace CDT en las páginas/frames ya abiertos, sin navegar."""
    for current in _paginas(page):
        for frame in current.frames:
            try:
                links = frame.locator("a[href*='cdt.reniec.gob.pe']")
                for index in range(links.count()):
                    href = links.nth(index).get_attribute("href") or ""
                    enlace = extraer_enlace(href)
                    if enlace:
                        return enlace
            except Exception:  # noqa: BLE001 - frame en transición
                continue
        for frame in current.frames:
            try:
                texto = frame.evaluate(
                    "() => document.body ? document.body.innerText : ''"
                )
            except Exception:  # noqa: BLE001 - frame en transición
                continue
            enlace = extraer_enlace(texto if isinstance(texto, str) else "")
            if enlace:
                return enlace
    return None


def _clic_visible(page: Page, patron: re.Pattern[str]) -> bool:
    for current in _paginas(page):
        for frame in current.frames:
            for locator in (
                frame.get_by_role("link", name=patron),
                frame.get_by_text(patron),
                frame.locator("a", has_text=patron),
            ):
                try:
                    for index in range(locator.count()):
                        item = locator.nth(index)
                        if item.is_visible():
                            item.click(timeout=10_000)
                            return True
                except Exception:  # noqa: BLE001 - sigue con otro frame/selector
                    continue
    return False


def buscar_enlace_cdt_en_buzon(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    credenciales: tuple[str, str, str] | None = None,
) -> str | None:
    """Devuelve el último enlace CDT del Buzón, o ``None`` si no está."""
    enlace = buscar_enlace_en_pagina(page)
    if enlace:
        return enlace
    _asegurar_menu(page, timeout_ms=timeout_ms, credenciales=credenciales)
    deadline = time.monotonic() + (timeout_ms / 1_000)
    while time.monotonic() < deadline and not _clic_visible(
        page, BUZON_MENSAJES_RE
    ):
        page.wait_for_timeout(500)

    page.wait_for_timeout(1_000)
    mensaje_abierto = False
    while time.monotonic() < deadline:
        enlace = buscar_enlace_en_pagina(page)
        if enlace:
            return enlace
        if not mensaje_abierto:
            mensaje_abierto = _clic_visible(page, MENSAJE_CDT_RE)
        page.wait_for_timeout(500)
    return buscar_enlace_en_pagina(page)


__all__ = ["buscar_enlace_cdt_en_buzon", "buscar_enlace_en_pagina"]
