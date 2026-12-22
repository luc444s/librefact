from __future__ import annotations

import argparse
import ipaddress
import logging
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from .credenciales_api import (
    DEFAULT_NAME,
    CredencialesApiError,
    abrir_credenciales_api,
    discover_app_url,
)
from .iniciar_sesion import DEFAULT_STATE, ejecutar_login, _load_env
from .solicitar_certificado import (
    CertificadoError,
    descargar_y_guardar,
    enviar_solicitud,
    extraer_enlace,
    preparar_solicitud,
)
from .usuario_secundario import (
    PERMISOS,
    UsuarioSecundarioError,
    datos_desde_env,
    preparar_registro,
    provisionar_usuario_secundario,
)


def _doctor() -> int:
    from importlib.metadata import version

    from playwright.sync_api import sync_playwright

    print(f"Python: {sys.executable}")
    print(f"Playwright: {version('playwright')}")

    with sync_playwright() as playwright:
        for name in ("firefox", "chromium"):
            executable = Path(getattr(playwright, name).executable_path)
            state = "sí" if executable.is_file() else "NO"
            print(f"{name}: {executable} (instalado: {state})")

    print(f"Estado por defecto: {DEFAULT_STATE}")
    print(f"Estado guardado: {'sí' if DEFAULT_STATE.is_file() else 'no'}")
    return 0


def _state(path: str) -> int:
    state_path = Path(path).expanduser().resolve()
    print(f"Ruta: {state_path}")
    if not state_path.is_file():
        print("Estado: no existe")
        return 0
    stat = state_path.stat()
    modified = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    print(f"Estado: existe ({stat.st_size} bytes, modificado {modified})")
    return 0


def _login(args: argparse.Namespace) -> int:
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


def _is_public_host(url: str) -> bool:
    """SUNAT exige un dominio; localhost e IPs son rechazados."""
    host = (urlparse(url).hostname or "").strip()
    if not host or host == "localhost" or "." not in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return True


def _credenciales_api(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    state_path = Path(args.state).expanduser().resolve()
    if not state_path.is_file():
        print(
            "No hay sesión guardada. Ejecuta primero: python -m automation login",
            file=sys.stderr,
        )
        return 2

    try:
        app_url = discover_app_url(args.url)
    except CredencialesApiError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"URL de aplicación: {app_url}")
    if not _is_public_host(app_url):
        print(
            "Aviso: SUNAT rechaza localhost/IP en la URL de la aplicación "
            "('El formato de la URL es inválido'). Para registrar usa un "
            "dominio público, por ejemplo --url https://tudominio.com.",
            file=sys.stderr,
        )

    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=not args.headed)
        context = browser.new_context(storage_state=str(state_path), locale="es-PE")
        try:
            credenciales = abrir_credenciales_api(
                context,
                nombre=args.nombre,
                url=app_url,
                timeout_ms=args.timeout,
                dry_run=args.dry_run,
            )
        except CredencialesApiError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            browser.close()

    if args.dry_run:
        print("Dry-run: formulario completado sin guardar en SUNAT.")
    print(f"Nombre: {credenciales.nombre}")
    print(f"URL: {credenciales.url}")
    print(f"ID: {credenciales.app_id or '(sin guardar)'}")
    print(f"CLAVE: {credenciales.clave or '(sin guardar)'}")
    return 0


def _usuario_secundario(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    state_path = Path(args.state).expanduser().resolve()
    if not state_path.is_file():
        print(
            "No hay sesión guardada. Ejecuta primero: python -m automation login",
            file=sys.stderr,
        )
        return 2

    _load_env()
    try:
        datos = datos_desde_env()
    except UsuarioSecundarioError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=not args.headed)
        context = browser.new_context(storage_state=str(state_path), locale="es-PE")
        page = context.new_page()
        try:
            _, rellenado = preparar_registro(page, timeout_ms=args.timeout)
        except UsuarioSecundarioError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:  # noqa: BLE001 - reportar el error real
            print(f"Error durante el registro: {exc}", file=sys.stderr)
            return 1
        finally:
            browser.close()

    print("Etapa 1: formulario de usuario secundario rellenado, sin guardar.")
    for etiqueta, valor in rellenado.filas:
        print(f"{etiqueta}: {valor}")
    return 0


def _certificado(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    state_path = Path(args.state).expanduser().resolve()
    _load_env()

    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=not args.headed)
        context = browser.new_context(
            storage_state=str(state_path) if state_path.is_file() else None,
            locale="es-PE",
        )
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())
        try:
            datos, ya_estaba = preparar_solicitud(
                page,
                timeout_ms=args.timeout,
                aceptar=not args.no_aceptar,
            )
            respuesta = ""
            guardado: dict[str, str] | None = None
            enlace = None
            if args.enviar:
                if args.no_aceptar:
                    raise CertificadoError(
                        "--enviar requiere aceptar los términos y condiciones"
                    )
                frame = next(
                    f for f in page.frames if "SolicitudCDT" in f.url
                )
                _, respuesta = enviar_solicitud(
                    page, frame, timeout_ms=args.timeout
                )
                enlace = extraer_enlace(respuesta)
                if args.descargar:
                    if not enlace:
                        raise CertificadoError(
                            "SUNAT no devolvió el enlace de descarga del CDT"
                        )
                    usuario = datos_desde_env()
                    guardado = descargar_y_guardar(
                        context,
                        enlace,
                        password=usuario.clave,
                        ruc=datos.get("RUC") or usuario.num_doc,
                        sol_user=usuario.usuario,
                        sol_password=usuario.clave,
                        timeout_ms=args.timeout,
                    )
        except CertificadoError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:  # noqa: BLE001 - reportar el error real
            print(f"Error durante la solicitud: {exc}", file=sys.stderr)
            return 1
        finally:
            browser.close()

    print("Solicitud de Certificado Digital Tributario abierta.")
    for etiqueta, valor in datos.items():
        print(f"{etiqueta}: {valor}")
    if ya_estaba is None:
        print("Términos y condiciones: pendientes (--no-aceptar).")
    else:
        estado = "ya estaban aceptados" if ya_estaba else "aceptados"
        print(f"Términos y condiciones: {estado}.")
    if args.enviar:
        print("Solicitud enviada a SUNAT.")
        print("Respuesta de SUNAT:")
        print(respuesta[:4_000])
        if enlace:
            print(f"Enlace de descarga: {enlace}")
        if guardado:
            print("Certificado guardado en:")
            for etiqueta, ruta in guardado.items():
                print(f"  {etiqueta}: {ruta}")
    else:
        print("Etapa 1: formulario listo, sin pulsar 'Enviar Solicitud'.")
    return 0


def _asignar_permisos(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    state_path = Path(args.state).expanduser().resolve()
    _load_env()
    try:
        datos = datos_desde_env()
    except UsuarioSecundarioError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(f"Usuario secundario: {datos.usuario}")
    print(f"Permisos del perfil: {len(PERMISOS)}")

    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=not args.headed)
        context = browser.new_context(
            storage_state=str(state_path) if state_path.is_file() else None,
            locale="es-PE",
        )
        page = context.new_page()
        try:
            resultados, creado, estado = provisionar_usuario_secundario(
                page,
                timeout_ms=args.timeout,
                guardar=not args.dry_run,
            )
        except UsuarioSecundarioError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:  # noqa: BLE001 - reportar el error real
            print(f"Error durante la asignación: {exc}", file=sys.stderr)
            return 1
        finally:
            browser.close()

    print(f"Usuario: {'creado' if creado else 'ya existía (programas modificados)'}")
    for resultado in resultados:
        estado_txt = "ya estaba" if resultado.ya_estaba else "marcado"
        print(f"- [{estado_txt}] {resultado.permiso.nombre}")

    if args.dry_run:
        print("Dry-run: permisos marcados en el navegador, sin guardar en SUNAT.")
        return 0

    print(f"Permisos verificados tras recargar SUNAT: {len(estado)}/{len(PERMISOS)}")
    return 0


def _onboarding(args: argparse.Namespace) -> int:
    from . import onboarding

    argv = ["--result", args.result, "--timeout", str(args.timeout)]
    if args.workdir:
        argv.extend(["--workdir", args.workdir])
    return onboarding.main(argv)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="automation",
        description="Automatización de SUNAT con Playwright",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    login = subparsers.add_parser("login", help="Iniciar sesión en SUNAT SOL")
    login.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    login.add_argument(
        "--headless",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    login.add_argument(
        "--keep-open",
        action="store_true",
        help="Dejar el navegador abierto hasta presionar Enter",
    )
    login.add_argument(
        "--state",
        default=str(DEFAULT_STATE),
        help="Ruta donde guardar la sesión",
    )
    login.add_argument("--timeout", type=int, default=45_000, help="Timeout en ms")
    login.add_argument("--ruc", help="RUC (si se omite, se pide por consola)")
    login.add_argument("--usuario", help="Usuario SOL (si se omite, se pide por consola)")
    login.add_argument(
        "--browser",
        choices=("firefox", "chromium"),
        default="firefox",
        help="Navegador de Playwright (por defecto firefox)",
    )
    login.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo abrir la página de login y verificar Playwright",
    )
    login.set_defaults(func=_login)

    doctor = subparsers.add_parser("doctor", help="Verificar Playwright y Chromium")
    doctor.set_defaults(func=lambda _args: _doctor())

    state = subparsers.add_parser("state", help="Ver el estado de sesión guardado")
    state.add_argument("--state", default=str(DEFAULT_STATE), help="Ruta del estado")
    state.set_defaults(func=lambda args: _state(args.state))

    api = subparsers.add_parser(
        "credenciales-api",
        aliases=["api"],
        help="Obtener/crear credenciales de API SUNAT",
    )
    api.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    api.add_argument("--state", default=str(DEFAULT_STATE), help="Ruta de la sesión")
    api.add_argument("--timeout", type=int, default=60_000, help="Timeout en ms")
    api.add_argument("--nombre", default=DEFAULT_NAME, help="Nombre de la aplicación")
    api.add_argument(
        "--url",
        help="URL de la aplicación (si se omite, se detecta automáticamente)",
    )
    api.add_argument(
        "--dry-run",
        action="store_true",
        help="Rellenar el formulario sin guardar en SUNAT",
    )
    api.set_defaults(func=_credenciales_api)

    usuarios = subparsers.add_parser(
        "usuario-secundario",
        aliases=["usuarios"],
        help="Rellenar el registro de un usuario secundario (sin guardar)",
    )
    usuarios.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    usuarios.add_argument("--state", default=str(DEFAULT_STATE), help="Ruta de la sesión")
    usuarios.add_argument("--timeout", type=int, default=60_000, help="Timeout en ms")
    usuarios.set_defaults(func=_usuario_secundario)

    permisos = subparsers.add_parser(
        "asignar-permisos",
        aliases=["permisos"],
        help="Marcar, guardar y verificar los 15 permisos del usuario secundario",
    )
    permisos.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    permisos.add_argument("--state", default=str(DEFAULT_STATE), help="Ruta de la sesión")
    permisos.add_argument("--timeout", type=int, default=60_000, help="Timeout en ms")
    permisos.add_argument(
        "--dry-run",
        action="store_true",
        help="Marcar permisos sin guardar ni verificar en SUNAT",
    )
    permisos.set_defaults(func=_asignar_permisos)

    certificado = subparsers.add_parser(
        "certificado",
        aliases=["cdt"],
        help="Abrir la solicitud de Certificado Digital Tributario y aceptar términos",
    )
    certificado.add_argument(
        "--headed",
        action="store_true",
        help="Mostrar el navegador (por defecto headless)",
    )
    certificado.add_argument(
        "--state", default=str(DEFAULT_STATE), help="Ruta de la sesión"
    )
    certificado.add_argument("--timeout", type=int, default=60_000, help="Timeout en ms")
    certificado.add_argument(
        "--no-aceptar",
        action="store_true",
        help="Abrir el formulario sin aceptar los términos y condiciones",
    )
    certificado.add_argument(
        "--enviar",
        action="store_true",
        help="Pulsar 'Enviar Solicitud' después de aceptar los términos",
    )
    certificado.add_argument(
        "--no-descargar",
        dest="descargar",
        action="store_false",
        help="No descargar ni guardar el CDT tras enviar la solicitud",
    )
    certificado.set_defaults(func=_certificado, descargar=True)

    onboarding = subparsers.add_parser(
        "onboarding",
        help="Modo no interactivo de onboarding (JSON por stdin y resultado privado)",
    )
    onboarding.add_argument(
        "--result",
        required=True,
        help="Ruta del archivo JSON temporal de resultado",
    )
    onboarding.add_argument(
        "--workdir",
        default=None,
        help="Directorio temporal privado de la ejecución",
    )
    onboarding.add_argument(
        "--timeout", type=int, default=60_000, help="Timeout en ms"
    )
    onboarding.set_defaults(func=_onboarding)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
