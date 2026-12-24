"""Extracción de enlaces de descarga del Certificado Digital Tributario."""

from __future__ import annotations

import re

CDT_LINK_RE = re.compile(r"https://cdt\.reniec\.gob\.pe/[A-Za-z0-9_-]+")


def extraer_enlace(texto: str) -> str | None:
    """Extrae el enlace de descarga del CDT de la respuesta de SUNAT."""
    match = CDT_LINK_RE.search(texto or "")
    return match.group(0) if match else None
