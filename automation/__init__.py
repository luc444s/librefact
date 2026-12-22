"""Automatización Playwright de SUNAT.

La importación del CLI es perezosa para permitir usar sub-módulos (por ejemplo
``automation.onboarding`` para el protocolo JSON) sin cargar Playwright.
"""

from __future__ import annotations

__all__ = ["main"]


def __getattr__(name: str):
    if name == "main":
        from .cli import main

        return main
    raise AttributeError(name)
