"""Solicitud de Certificado Digital Tributario (CDT) en SUNAT.

Etapa 1: busca “cert” en el menú, abre **Solicitar Certificado Digital
Tributario** y acepta los términos y condiciones. No envía la solicitud.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import BrowserContext, Frame, Page

from .buzon import buscar_enlace_en_pagina
from .enlaces import extraer_enlace
from .usuario_secundario import (
    UsuarioSecundarioError,
    _asegurar_menu,
    _cerrar_alertas,
    _retry,
)

MENU_SEARCH_TERM = "cert"
RESULT_TEXT = "Solicitar Certificado Digital Tributario"
CDT_FRAME_MARKER = "SolicitudCDT"
TERMS_CHECKBOX = "#chkAcepTermimo"
SUBMIT_BUTTON = "#btnEnviar"
DEFAULT_STORE_ROOT = Path(__file__).resolve().parent.parent / "secrets" / "sunat"

logger = logging.getLogger(__name__)


class CertificadoError(UsuarioSecundarioError):
    pass


class CertificadoPendienteError(CertificadoError):
    """SUNAT ya tiene una solicitud CDT y muestra su enlace en el Buzón."""

    def __init__(self, enlace: str) -> None:
        super().__init__("SUNAT mostró una solicitud CDT existente en el Buzón.")
        self.enlace = enlace


def _escribir_busqueda(page: Page, timeout_ms: int) -> None:
    search = page.locator("#txtBusca")
    search.wait_for(state="visible", timeout=timeout_ms)
    search.click(timeout=timeout_ms)
    search.fill("")
    search.press_sequentially(MENU_SEARCH_TERM, delay=90)
    page.wait_for_timeout(2_000)


def abrir_solicitud(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    credenciales: tuple[str, str, str] | None = None,
) -> Frame:
    """Busca “cert” y abre el formulario de solicitud del CDT."""
    _asegurar_menu(page, timeout_ms=timeout_ms, credenciales=credenciales)
    _cerrar_alertas(page.main_frame)

    _retry(
        "buscar 'cert' en el menú SOL",
        lambda: _escribir_busqueda(page, timeout_ms),
        attempts=3,
    )

    resultado = page.get_by_text(RESULT_TEXT, exact=False)
    if resultado.count() == 0:
        raise CertificadoError(
            f"No se encontró '{RESULT_TEXT}' al buscar '{MENU_SEARCH_TERM}'"
        )

    def _click() -> None:
        for index in range(resultado.count()):
            if resultado.nth(index).is_visible():
                resultado.nth(index).click(timeout=10_000)
                return
        raise CertificadoError(f"'{RESULT_TEXT}' no está visible en el menú")

    _retry(f"abrir '{RESULT_TEXT}'", _click, attempts=3)

    deadline = time.monotonic() + (timeout_ms / 1_000)
    while time.monotonic() < deadline:
        for frame in page.frames:
            try:
                if (
                    CDT_FRAME_MARKER in frame.url
                    and frame.locator(TERMS_CHECKBOX).count() > 0
                ):
                    return frame
            except Exception:  # noqa: BLE001 - frame en transición
                continue
        enlace = buscar_enlace_en_pagina(page)
        if enlace:
            raise CertificadoPendienteError(enlace)
        page.wait_for_timeout(500)
    raise CertificadoError(
        "No se cargó el formulario de solicitud CDT de SUNAT"
    )


def aceptar_terminos(frame: Frame, *, timeout_ms: int = 30_000) -> bool:
    """Marca “Acepto los términos y condiciones”. Devuelve si ya estaba."""
    checkbox = frame.locator(TERMS_CHECKBOX)
    checkbox.wait_for(state="visible", timeout=timeout_ms)
    ya_estaba = checkbox.is_checked()
    if not ya_estaba:
        checkbox.check(timeout=timeout_ms)
    if not checkbox.is_checked():
        raise CertificadoError(
            "No se pudo aceptar los términos y condiciones del CDT"
        )
    return ya_estaba


def enviar_solicitud(
    page: Page,
    frame: Frame,
    *,
    timeout_ms: int = 60_000,
) -> tuple[Frame, str]:
    """Pulsa “Enviar Solicitud” y devuelve el frame con la respuesta de SUNAT."""
    boton = frame.locator(SUBMIT_BUTTON)
    if boton.count() == 0:
        raise CertificadoError("No se encontró el botón 'Enviar Solicitud'")
    boton.first.click(timeout=timeout_ms)
    page.wait_for_timeout(1_000)

    # SUNAT pide confirmación en un jAlert con botones Sí / No.
    confirmar = frame.locator("a.ja_btn.confirmBtn")
    try:
        confirmar.first.wait_for(state="visible", timeout=15_000)
        confirmar.first.click(timeout=10_000)
    except Exception:  # noqa: BLE001 - no siempre aparece el confirm
        logger.info("No apareció confirmación '¿Está seguro?'; se continúa")

    deadline = time.monotonic() + (timeout_ms / 1_000)
    ultimo = ""
    while time.monotonic() < deadline:
        page.wait_for_timeout(500)
        try:
            cuerpo = frame.evaluate("() => document.body ? document.body.innerText : ''")
            sigue_formulario = (
                frame.locator(TERMS_CHECKBOX).count() > 0
                and frame.locator(SUBMIT_BUTTON).count() > 0
            )
        except Exception:  # noqa: BLE001 - frame en navegación
            continue
        if cuerpo.strip():
            ultimo = cuerpo.strip()
        if not sigue_formulario and ultimo:
            return frame, ultimo

    if ultimo:
        return frame, ultimo
    raise CertificadoError("SUNAT no devolvió una respuesta tras enviar la solicitud")


def _datos_contribuyente(frame: Frame) -> dict[str, str]:
    valores = {}
    for clave, selector in (
        ("RUC", "#pjNroRuc"),
        ("Razón social", "#razonSocial"),
        ("Correo", "#pjEmail"),
        ("Celular", "#pnCelular"),
    ):
        locator = frame.locator(selector)
        if locator.count():
            valores[clave] = locator.first.input_value().strip()
    return valores


def preparar_solicitud(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    aceptar: bool = True,
    credenciales: tuple[str, str, str] | None = None,
) -> tuple[dict[str, str], bool | None]:
    """Deja el formulario CDT abierto (y los términos aceptados si aplica)."""
    frame = abrir_solicitud(
        page, timeout_ms=timeout_ms, credenciales=credenciales
    )
    frame.wait_for_timeout(500)
    datos = _datos_contribuyente(frame)
    ya_estaba = aceptar_terminos(frame) if aceptar else None

    # La etapa 1 se detiene aquí: no se pulsa Enviar Solicitud.
    if frame.locator(SUBMIT_BUTTON).count():
        logger.info("Formulario CDT listo; 'Enviar Solicitud' no fue pulsado")
    return datos, ya_estaba


def _openssl_pkcs12(argumentos: list[str], password: str) -> None:
    """Ejecuta openssl pkcs12 sin exponer la contraseña en la línea de comandos."""
    entorno = os.environ.copy()
    entorno["LIBREFACT_P12_PASSWORD"] = password

    def _run(extra: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["openssl", argumentos[0], *extra, *argumentos[1:]],
            capture_output=True,
            text=True,
            env=entorno,
        )

    resultado = _run([])
    if resultado.returncode != 0 and "RC2" in (resultado.stderr or ""):
        resultado = _run(["-legacy"])
    if resultado.returncode != 0:
        detalle = (resultado.stderr or "").strip().splitlines()
        raise CertificadoError(
            "No se pudo procesar el PKCS#12: "
            + (detalle[-1] if detalle else "error de openssl")
        )


def guardar_certificado(
    p12_path: Path,
    *,
    password: str,
    ruc: str,
    sol_user: str,
    sol_password: str,
    store_root: Path | None = None,
) -> dict[str, str]:
    """Guarda el P12 y el PEM (certificado + clave) en el almacén de la app."""
    root = store_root or DEFAULT_STORE_ROOT
    destino = Path(root) / ruc
    destino.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(destino, 0o700)

    with tempfile.TemporaryDirectory(prefix="librefact-cdt-") as tmp:
        leaf = Path(tmp) / "leaf.pem"
        key = Path(tmp) / "key.pem"
        base = ["-in", str(p12_path), "-passin", "env:LIBREFACT_P12_PASSWORD"]
        _openssl_pkcs12(["pkcs12", *base, "-clcerts", "-nokeys", "-out", str(leaf)], password)
        _openssl_pkcs12(["pkcs12", *base, "-nocerts", "-nodes", "-out", str(key)], password)

        if not leaf.is_file() or not key.is_file():
            raise CertificadoError("El PKCS#12 no contiene certificado y clave")
        pem = leaf.read_text(encoding="utf-8") + key.read_text(encoding="utf-8")

    p12_destino = destino / "certificate.p12"
    pem_destino = destino / "certificate.pem"
    credenciales_destino = destino / "credentials.json"

    p12_destino.write_bytes(Path(p12_path).read_bytes())
    pem_destino.write_text(pem, encoding="utf-8")
    credenciales_destino.write_text(
        json.dumps(
            {"sol_user": sol_user, "sol_password": sol_password},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    for archivo in (p12_destino, pem_destino, credenciales_destino):
        os.chmod(archivo, 0o600)

    return {
        "directorio": str(destino),
        "p12": str(p12_destino),
        "pem": str(pem_destino),
        "credenciales": str(credenciales_destino),
    }


def descargar_y_guardar(
    context: BrowserContext,
    enlace: str,
    *,
    password: str,
    ruc: str,
    sol_user: str,
    sol_password: str,
    store_root: Path | None = None,
    timeout_ms: int = 60_000,
) -> dict[str, str]:
    """Descarga el CDT con ``password`` y lo guarda en el almacén de la app."""
    page = context.new_page()
    try:
        page.goto(enlace, wait_until="networkidle", timeout=timeout_ms)
        ruc_mostrado = page.input_value("#username").strip()
        if ruc_mostrado and ruc_mostrado != ruc:
            raise CertificadoError(
                f"El enlace corresponde al RUC {ruc_mostrado}, no a {ruc}"
            )
        if not ruc_mostrado:
            page.fill("#username", ruc)
        page.fill("#password", password)
        page.fill("#repassword", password)
        with page.expect_download(timeout=timeout_ms) as descarga_info:
            page.click("#button")
        descarga = descarga_info.value
        with tempfile.TemporaryDirectory(prefix="librefact-cdt-dl-") as tmp:
            p12 = Path(tmp) / "certificado.p12"
            descarga.save_as(str(p12))
            if not p12.is_file() or p12.stat().st_size == 0:
                raise CertificadoError("SUNAT no entregó un archivo PKCS#12 válido")
            return guardar_certificado(
                p12,
                password=password,
                ruc=ruc,
                sol_user=sol_user,
                sol_password=sol_password,
                store_root=store_root,
            )
    finally:
        page.close()


__all__ = [
    "CDT_FRAME_MARKER",
    "CertificadoError",
    "CertificadoPendienteError",
    "TERMS_CHECKBOX",
    "abrir_solicitud",
    "aceptar_terminos",
    "descargar_y_guardar",
    "extraer_enlace",
    "guardar_certificado",
    "preparar_solicitud",
]
