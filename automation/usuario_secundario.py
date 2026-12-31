"""Creación de un usuario secundario SOL en SUNAT.

Etapa 1: navega hasta el formulario de registro y lo rellena con los datos
``TUTOBOT_*`` de ``automation/.env``, sin guardar nada en SUNAT.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field

from playwright.sync_api import Frame, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

MENU_URL = "https://e-menu.sunat.gob.pe/cl-ti-itmenu/MenuInternet.htm?pestana=*&agrupacion=*"
USUARIO_MENU_ID = "aOpcionUsuario2"
USUARIO_MENU_LI_ID = "liOpcionUsuario2"
ADMIN_LINK_TEXT = "Administración de usuarios secundarios"
CREAR_BUTTON_VALUE = "Crear Usuario"
REGISTRO_URL_MARKER = "RegistroUsuario.htm"
TIPO_DOC_DNI = "1"
TIPO_DOC_LABELS = {
    "1": "DOC. NACIONAL DE IDENTIDAD (DNI)",
    "4": "CARNÉ DE EXTRANJERÍA",
    "7": "PASAPORTE",
}
ASIGNACION_URL_MARKER = "AdmUsersSec.htm"
CONFIRMAR_URL_MARKER = "AdmUsersSec.htm"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Permiso:
    id: str
    nombre: str
    ruta: str


# Perfil de 15 permisos para el usuario secundario de facturación electrónica.
# Los ids son los identificadores HTML de los checkboxes de SUNAT; la ruta se
# usa solo para mensajes de error descriptivos.
PERMISOS: tuple[Permiso, ...] = (
    Permiso(
        "a_80_1_1_1_1",
        "Gestión Credenciales de API SUNAT",
        "TRIBUTARIOS > Credenciales de API SUNAT > Credenciales de API SUNAT "
        "> Credenciales de API SUNAT > Gestión > Gestión Credenciales de API SUNAT",
    ),
    Permiso(
        "a_62_1_1_1_1",
        "Emisión de GRE",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Emisión de GRE > Emisión de GRE > Emisión de GRE",
    ),
    Permiso(
        "a_62_1_2_1_1",
        "Emisión de GRE - por eventos",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Emisión de GRE - por eventos > Emisión de GRE - por "
        "eventos > Emisión de GRE - por eventos",
    ),
    Permiso(
        "a_62_1_3_1_1",
        "Baja de GRE",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Baja de GRE > Baja de GRE > Baja de GRE",
    ),
    Permiso(
        "a_62_1_4_1_1",
        "Pendiente de revisión",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > No conformidad de GRE > No conformidad de GRE > "
        "Pendiente de revisión",
    ),
    Permiso(
        "a_62_1_5_1_1",
        "Consulta de GRE",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Consulta de GRE > Consulta de GRE > Consulta de GRE",
    ),
    Permiso(
        "a_62_1_6_1_1",
        "Catálogo de frecuentes",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Catálogo de frecuentes > Catálogo de frecuentes > "
        "Catálogo de frecuentes",
    ),
    Permiso(
        "a_62_1_7_1_1",
        "Consulta de obligados",
        "TRIBUTARIOS > Guía de Remisión Electrónica > Guía de Remisión "
        "Electrónica > Consulta de obligados > Consulta de obligados > "
        "Consulta de obligados",
    ),
    Permiso(
        "a_11_7_1_1_1",
        "Servicio de Envío de Documentos Electrónicos por Servicio Web",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Servicio de Envío de Documentos Electrónicos > "
        "grupo > Servicio de Envío de Documentos Electrónicos por Servicio Web",
    ),
    Permiso(
        "a_11_7_1_1_2",
        "Servicio de Envío de Documentos Electrónicos por Servicio Web",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Servicio de Envío de Documentos Electrónicos > "
        "grupo > Servicio de Envío de Documentos Electrónicos por Servicio Web",
    ),
    Permiso(
        "a_11_7_2_1_1",
        "Registro y Mantenimiento de Correo y Certificados Digitales",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Certificado Digital > Certificado digital > Registro "
        "y Mantenimiento de Correo y Certificados Digitales",
    ),
    Permiso(
        "a_11_7_3_1_1",
        "Consultar Envío de Comprobante de Pago  Electrónicos",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Consultar Envíos de CPE > Consultas de envíos de CPE "
        "> Consultar Envío de Comprobante de Pago  Electrónicos",
    ),
    Permiso(
        "a_11_7_3_1_2",
        "Consultar Envío de Comunicación de Bajas",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Consultar Envíos de CPE > Consultas de envíos de CPE "
        "> Consultar Envío de Comunicación de Bajas",
    ),
    Permiso(
        "a_11_7_3_1_3",
        "Consultar Envío de Resumen de Boletas de Venta Electrónica",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Consultar Envíos de CPE > Consultas de envíos de CPE "
        "> Consultar Envío de Resumen de Boletas de Venta Electrónica",
    ),
    Permiso(
        "a_11_7_3_1_4",
        "Consultar Disponibilidad del Servidor",
        "TRIBUTARIOS > Comprobantes de pago > SEE - Del Contribuyente y Envío "
        "de Documentos > Consultar Envíos de CPE > Consultas de envíos de CPE "
        "> Consultar Disponibilidad del Servidor",
    ),
)


@dataclass(frozen=True)
class ResultadoPermiso:
    permiso: Permiso
    ya_estaba: bool
    marcado: bool


def _retry(descripcion: str, fn, *, attempts: int = 3, delay: float = 0.8):
    """Ejecuta ``fn`` con reintentos y error descriptivo."""
    ultimo: Exception | None = None
    for intento in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - se reintenta y se reporta
            ultimo = exc
            logger.warning("%s: intento %s/%s falló: %s", descripcion, intento, attempts, exc)
            if intento < attempts:
                time.sleep(delay)
    raise UsuarioSecundarioError(f"{descripcion} falló tras {attempts} intentos: {ultimo}")


class UsuarioSecundarioError(RuntimeError):
    pass


@dataclass(frozen=True)
class UsuarioSecundario:
    tipo_doc: str
    num_doc: str
    nombres: str
    apellidos: str
    email: str
    usuario: str
    clave: str = field(repr=False)

    @property
    def filas(self) -> list[tuple[str, str]]:
        return [
            ("Tipo de Documento", TIPO_DOC_LABELS.get(self.tipo_doc, self.tipo_doc)),
            ("Número de Documento", self.num_doc),
            ("Nombres", self.nombres),
            ("Apellidos completos", self.apellidos),
            ("Correo Electrónico", self.email),
            ("Usuario", self.usuario),
            ("Clave", "*" * len(self.clave)),
        ]


def _wait_for_frame(
    page: Page,
    predicate,
    *,
    timeout_ms: int,
) -> Frame:
    deadline = time.monotonic() + (timeout_ms / 1_000)
    while time.monotonic() < deadline:
        for frame in page.frames:
            try:
                if predicate(frame):
                    return frame
            except Exception:  # noqa: BLE001 - frame en transición
                continue
        page.wait_for_timeout(500)
    raise UsuarioSecundarioError("No se cargó el frame esperado de SUNAT")


def _credenciales_sesion(
    credenciales: tuple[str, str, str] | None = None,
) -> tuple[str, str, str]:
    if credenciales is not None:
        ruc, usuario, clave = (str(valor or "").strip() for valor in credenciales)
        faltantes = [
            nombre
            for nombre, valor in (
                ("RUC", ruc),
                ("usuario SOL", usuario),
                ("clave SOL", clave),
            )
            if not valor
        ]
        if faltantes:
            raise UsuarioSecundarioError(
                "Faltan credenciales SOL para la automatización: " + ", ".join(faltantes)
            )
        return ruc, usuario, clave

    valores = {
        "RUC": os.getenv("SUNAT_RUC", "").strip(),
        "usuario": os.getenv("SUNAT_USUARIO", "").strip(),
        "clave": os.getenv("SUNAT_CLAVE", "").strip(),
    }
    faltantes = [nombre for nombre, valor in valores.items() if not valor]
    if faltantes:
        raise UsuarioSecundarioError(
            "Faltan credenciales SUNAT en automation/.env: " + ", ".join(faltantes)
        )
    return valores["RUC"], valores["usuario"], valores["clave"]


def _menu_visible(page: Page, timeout_ms: int) -> bool:
    try:
        page.wait_for_selector(
            "#txtBusca", state="visible", timeout=max(1_000, min(timeout_ms, 15_000))
        )
        return True
    except Exception:  # noqa: BLE001 - timeout o navegación en curso
        return False


def _asegurar_menu(
    page: Page,
    *,
    timeout_ms: int,
    credenciales: tuple[str, str, str] | None = None,
) -> None:
    """Abre el menú SOL principal; si la sesión caducó, inicia sesión de nuevo."""
    from .iniciar_sesion import iniciar_sesion

    if "MenuInternet.htm" in page.url and _menu_visible(page, 5_000):
        return
    try:
        page.goto(MENU_URL, wait_until="domcontentloaded", timeout=timeout_ms)
    except Exception:  # noqa: BLE001 - otra navegación del mismo SUNAT la interrumpe
        pass
    if _menu_visible(page, timeout_ms):
        return

    ruc, usuario, clave = _credenciales_sesion(credenciales)
    if not iniciar_sesion(
        page,
        ruc=ruc,
        usuario=usuario,
        clave=clave,
        timeout_ms=timeout_ms,
    ):
        raise UsuarioSecundarioError("No se pudo iniciar sesión en SUNAT")
    if not _menu_visible(page, timeout_ms):
        raise UsuarioSecundarioError(
            "El menú principal de SUNAT no mostró el buscador de opciones."
        )


def abrir_lista_usuarios(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    credenciales: tuple[str, str, str] | None = None,
) -> Frame:
    """Pasa el mouse por “Bienvenido” y entra a usuarios secundarios."""
    _asegurar_menu(page, timeout_ms=timeout_ms, credenciales=credenciales)
    page.hover(f"#{USUARIO_MENU_ID}", timeout=timeout_ms)
    page.wait_for_timeout(500)

    link = page.locator(
        f"#{USUARIO_MENU_LI_ID} ul.dropdown-menu a", has_text=ADMIN_LINK_TEXT
    )
    if link.count() == 0:
        raise UsuarioSecundarioError(
            f"No se encontró '{ADMIN_LINK_TEXT}' en el menú de usuario"
        )
    link.first.click()

    lista = _wait_for_frame(
        page,
        lambda frame: frame.locator(f"input[value='{CREAR_BUTTON_VALUE}']").count() > 0,
        timeout_ms=timeout_ms,
    )
    _cerrar_alertas(lista)
    return lista


def abrir_registro_usuario(lista: Frame, *, timeout_ms: int = 60_000) -> Frame:
    """Pulsa “Crear Usuario” y devuelve el frame del formulario de registro."""
    lista.locator(f"input[value='{CREAR_BUTTON_VALUE}']").first.click()
    return _wait_for_frame(
        lista.page,
        lambda frame: REGISTRO_URL_MARKER in frame.url
        and frame.locator("#txtnumdoc").count() > 0,
        timeout_ms=timeout_ms,
    )


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def datos_desde_env() -> UsuarioSecundario:
    """Lee TUTOBOT_* de automation/.env (cargado por ``_load_env``)."""
    tipo_doc = _env("TUTOBOT_TIPO_DOC") or TIPO_DOC_DNI
    num_doc = _env("TUTOBOT_DNI")
    nombres = _env("TUTOBOT_NOMBRES")
    apellidos = _env("TUTOBOT_APELLIDOS")
    email = _env("TUTOBOT_EMAIL")
    usuario = _env("TUTOBOT_USER")
    clave = _env("TUTOBOT_PASS")

    faltantes = [
        nombre
        for nombre, valor in (
            ("TUTOBOT_DNI", num_doc),
            ("TUTOBOT_USER", usuario),
            ("TUTOBOT_PASS", clave),
        )
        if not valor
    ]
    if faltantes:
        raise UsuarioSecundarioError(
            "Faltan variables en automation/.env: " + ", ".join(faltantes)
        )
    if tipo_doc != TIPO_DOC_DNI and not (nombres and apellidos):
        raise UsuarioSecundarioError(
            "Para documentos distintos a DNI define TUTOBOT_NOMBRES y "
            "TUTOBOT_APELLIDOS en automation/.env"
        )
    if len(usuario) != 8:
        raise UsuarioSecundarioError(
            "TUTOBOT_USER debe tener exactamente 8 caracteres (SUNAT lo exige)"
        )
    if not 8 <= len(clave) <= 12:
        raise UsuarioSecundarioError(
            "TUTOBOT_PASS debe tener entre 8 y 12 caracteres"
        )
    if not re.fullmatch(r"[A-Za-z0-9+\-_,@*]+", clave):
        raise UsuarioSecundarioError(
            "TUTOBOT_PASS solo admite letras, números y +,-,_,@,* "
            "(SUNAT rechaza otros caracteres como #)"
        )
    return UsuarioSecundario(
        tipo_doc=tipo_doc,
        num_doc=num_doc,
        nombres=nombres,
        apellidos=apellidos,
        email=email,
        usuario=usuario,
        clave=clave,
    )


def _seleccionar_tipo_doc(frame: Frame, tipo_doc: str) -> None:
    """Selecciona el tipo de documento y verifica que quedó aplicado."""
    selector = frame.locator("#seltipdoc")
    if tipo_doc == TIPO_DOC_DNI:
        try:
            selector.select_option(label="DOC. NACIONAL DE IDENTIDAD")
        except PlaywrightTimeoutError:
            selector.select_option(value=TIPO_DOC_DNI)
    else:
        selector.select_option(value=tipo_doc)

    seleccionado = selector.input_value()
    if seleccionado != tipo_doc:
        raise UsuarioSecundarioError(
            f"No se pudo seleccionar el tipo de documento {tipo_doc} "
            f"(quedó {seleccionado!r})"
        )


def rellenar_registro(frame: Frame, datos: UsuarioSecundario) -> None:
    """Completa el formulario de registro sin pulsar Siguiente ni Guardar."""
    _seleccionar_tipo_doc(frame, datos.tipo_doc)

    frame.locator("#txtnumdoc").fill(datos.num_doc)
    if datos.nombres:
        frame.locator("#txtnombre").fill(datos.nombres)
    if datos.apellidos:
        frame.locator("#txtapellidos").fill(datos.apellidos)
    if datos.email:
        frame.locator("#txtemail").fill(datos.email)
    frame.locator("#usuario").fill(datos.usuario)
    frame.locator("#pass1").fill(datos.clave)
    frame.locator("#pass2").fill(datos.clave)


def leer_registro(frame: Frame) -> UsuarioSecundario:
    return UsuarioSecundario(
        tipo_doc=frame.locator("#seltipdoc").input_value(),
        num_doc=frame.locator("#txtnumdoc").input_value().strip(),
        nombres=frame.locator("#txtnombre").input_value().strip(),
        apellidos=frame.locator("#txtapellidos").input_value().strip(),
        email=frame.locator("#txtemail").input_value().strip(),
        usuario=frame.locator("#usuario").input_value().strip(),
        clave=frame.locator("#pass1").input_value(),
    )


def preparar_registro(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    datos: UsuarioSecundario | None = None,
    credenciales: tuple[str, str, str] | None = None,
) -> tuple[Frame, UsuarioSecundario]:
    """Etapa 1: deja el formulario de usuario secundario relleno, sin guardar."""
    page.on("dialog", lambda dialog: dialog.accept())
    lista = abrir_lista_usuarios(
        page, timeout_ms=timeout_ms, credenciales=credenciales
    )
    registro = abrir_registro_usuario(lista, timeout_ms=timeout_ms)
    page.wait_for_timeout(800)

    datos = datos or datos_desde_env()
    rellenar_registro(registro, datos)
    return registro, leer_registro(registro)


def _rama_de(permiso_id: str) -> str:
    """Nodo de nivel 3 que agrupa el checkbox (el que se pulsa en el árbol)."""
    return "_".join(permiso_id.split("_")[:4])


def _esperar_arbol(frame: Frame, *, timeout_ms: int) -> None:
    frame.wait_for_function(
        "() => { try { return typeof jQuery !== 'undefined' "
        "&& typeof lOpcionesMenu !== 'undefined' "
        "&& jQuery('#jstree1').data('jstree') !== undefined; } "
        "catch (e) { return false; } }",
        timeout=timeout_ms,
    )
    frame.evaluate("() => jQuery('#jstree1').jstree('open_all')")
    frame.wait_for_function(
        "() => document.querySelectorAll('#jstree1 a.jstree-anchor').length > 3",
        timeout=timeout_ms,
    )


def _abrir_rama(frame: Frame, rama: str) -> None:
    abierto = frame.evaluate(
        """(b) => {
            const links = Array.from(document.querySelectorAll('#jstree1 a.jstree-anchor'));
            const a = links.find(el => (el.getAttribute('onclick') || '').includes("'" + b + "'"));
            if (!a) return false;
            a.click();
            return true;
        }""",
        rama,
    )
    if not abierto:
        raise UsuarioSecundarioError(
            f"No se encontró la rama {rama} en el árbol de opciones"
        )
    frame.locator("#tbOpciones input[type=checkbox]").first.wait_for(
        state="attached", timeout=10_000
    )


def _marcar_permiso(frame: Frame, permiso: Permiso) -> ResultadoPermiso:
    rama = _rama_de(permiso.id)

    def _paso() -> ResultadoPermiso:
        _abrir_rama(frame, rama)
        checkbox = frame.locator(
            f"#tbOpciones input[type=checkbox][id='{permiso.id}']"
        )
        if checkbox.count() == 0:
            raise UsuarioSecundarioError(
                f"No existe el permiso '{permiso.nombre}' en la ruta "
                f"{permiso.ruta}"
            )
        ya_estaba = checkbox.first.is_checked()
        if not ya_estaba:
            checkbox.first.check()
        if not checkbox.first.is_checked():
            raise UsuarioSecundarioError(
                f"No se pudo marcar el permiso '{permiso.nombre}' en la ruta "
                f"{permiso.ruta}"
            )
        flag = frame.evaluate(
            "(pid) => { const p = (typeof opcionesNivel5 !== 'undefined' "
            "? opcionesNivel5 : []).find(o => o.id === pid); "
            "return p ? p.ischecked : null; }",
            permiso.id,
        )
        if flag != 1:
            raise UsuarioSecundarioError(
                f"SUNAT no registró el estado del permiso '{permiso.nombre}' "
                f"en la ruta {permiso.ruta}"
            )
        return ResultadoPermiso(permiso=permiso, ya_estaba=ya_estaba, marcado=True)

    return _retry(
        f"marcar permiso '{permiso.nombre}' ({permiso.id})",
        _paso,
        attempts=3,
        delay=1.0,
    )


def asignar_permisos(
    frame: Frame,
    *,
    timeout_ms: int = 60_000,
    permisos: tuple[Permiso, ...] = PERMISOS,
) -> list[ResultadoPermiso]:
    """Marca el perfil de permisos sin desmarcar opciones existentes."""
    _esperar_arbol(frame, timeout_ms=timeout_ms)
    resultados = []
    for permiso in permisos:
        resultado = _marcar_permiso(frame, permiso)
        logger.info(
            "Permiso %s: %s",
            "ya marcado" if resultado.ya_estaba else "marcado",
            permiso.nombre,
        )
        resultados.append(resultado)
    return resultados


def _cerrar_alertas(frame: Frame) -> None:
    try:
        frame.evaluate(
            "() => { try {"
            "  jQuery('.ja_wrap, .ja_box, .ja_btns, .jAlert, .jAlert-overlay')"
            "    .remove();"
            "} catch (e) {} }"
        )
    except Exception:  # noqa: BLE001 - la alerta es cosmética
        pass


def _usuario_existe(lista: Frame, usuario: str) -> bool:
    if lista.get_by_role("link", name=usuario, exact=True).count() > 0:
        return True
    try:
        return bool(
            lista.evaluate(
                "(u) => Array.from(document.querySelectorAll('a, td')).some("
                "el => (el.textContent || '').trim() === u)",
                usuario,
            )
        )
    except Exception:  # noqa: BLE001 - frame en transición
        return False


def abrir_modificacion(
    page: Page,
    lista: Frame,
    usuario: str,
    *,
    timeout_ms: int = 60_000,
) -> Frame:
    """Selecciona el usuario en la lista y abre “Modificar Programas”."""
    enlace = lista.get_by_role("link", name=usuario, exact=True)
    if enlace.count() == 0:
        raise UsuarioSecundarioError(
            f"El usuario {usuario} no aparece en Administración de usuarios secundarios"
        )
    # Subir solo al <tr> más cercano: hay tablas anidadas y un <tr> externo
    # contendría los radios de varios usuarios.
    fila = enlace.first.locator("xpath=ancestor::tr[1]")
    radio = fila.locator("input[name='userSecundario']")
    if radio.count() != 1:
        raise UsuarioSecundarioError(
            f"No se pudo identificar la fila del usuario {usuario} "
            f"({radio.count()} selectores encontrados)"
        )
    radio.check()
    lista.locator("input[value='Modificar Programas']").click()
    return _wait_for_frame(
        page,
        lambda f: "AdmUsersSec" in f.url and f.locator("#jstree1").count() > 0,
        timeout_ms=timeout_ms,
    )


def abrir_o_crear_usuario(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    datos: UsuarioSecundario | None = None,
    credenciales: tuple[str, str, str] | None = None,
) -> tuple[Frame, bool]:
    """Devuelve el frame de asignación; crea el usuario solo si no existe."""
    datos = datos or datos_desde_env()
    lista = abrir_lista_usuarios(
        page, timeout_ms=timeout_ms, credenciales=credenciales
    )
    usuario = datos.usuario

    if _usuario_existe(lista, usuario):
        logger.info("El usuario %s ya existe; se modifican sus programas", usuario)
        return abrir_modificacion(page, lista, usuario, timeout_ms=timeout_ms), False

    registro = abrir_registro_usuario(lista, timeout_ms=timeout_ms)
    page.wait_for_timeout(800)
    rellenar_registro(registro, datos)
    registro.locator("input[value='Siguiente']").click()

    confirmacion = _wait_for_frame(
        page,
        lambda f: f.locator("input[value='Asignar Programas']").count() > 0,
        timeout_ms=timeout_ms,
    )
    confirmacion.locator("input[value='Asignar Programas']").first.click()
    asignacion = _wait_for_frame(
        page,
        lambda f: "AdmUsersSec" in f.url and f.locator("#jstree1").count() > 0,
        timeout_ms=timeout_ms,
    )
    return asignacion, True


def guardar_permisos(
    page: Page,
    asignacion: Frame,
    *,
    timeout_ms: int = 60_000,
) -> Frame:
    """Confirma el resumen, pulsa Grabar y devuelve la lista de usuarios."""
    asignacion.locator("input[value='Siguiente']").click()
    resumen = _wait_for_frame(
        page,
        lambda f: f.locator("input[value='Grabar']").count() > 0,
        timeout_ms=timeout_ms,
    )
    resumen.locator("input[value='Grabar']").click()

    lista = _wait_for_frame(
        page,
        lambda f: f.locator("input[value='Crear Usuario']").count() > 0,
        timeout_ms=timeout_ms,
    )
    texto = lista.evaluate("() => document.body.innerText")
    if "registrados satisfactoriamente" not in texto:
        raise UsuarioSecundarioError(
            "SUNAT no confirmó el registro del usuario y sus opciones"
        )
    _cerrar_alertas(lista)
    return lista


def verificar_permisos(
    page: Page,
    usuario: str,
    *,
    timeout_ms: int = 60_000,
    permisos: tuple[Permiso, ...] = PERMISOS,
) -> dict[str, str]:
    """Recarga la lista, reabre los programas y valida la persistencia."""
    lista = _wait_for_frame(
        page,
        lambda f: f.locator("input[value='Crear Usuario']").count() > 0,
        timeout_ms=timeout_ms,
    )
    _cerrar_alertas(lista)
    asignacion = abrir_modificacion(page, lista, usuario, timeout_ms=timeout_ms)
    asignacion.wait_for_function(
        "() => typeof lOpcionesMenu !== 'undefined'",
        timeout=timeout_ms,
    )
    estado = asignacion.evaluate(
        "() => Object.fromEntries((typeof lOpcionesMenu !== 'undefined' "
        "? lOpcionesMenu : []).filter(o => o.ischecked == 1 && o.nivel == 5) "
        ".map(o => [o.id, o.des_nombre]))"
    )
    faltantes = [p for p in permisos if p.id not in estado]
    if faltantes:
        detalle = "; ".join(f"{p.nombre} ({p.ruta})" for p in faltantes)
        raise UsuarioSecundarioError(
            f"Los permisos no persistieron tras recargar SUNAT: {detalle}"
        )
    return estado


def provisionar_usuario_secundario(
    page: Page,
    *,
    timeout_ms: int = 60_000,
    guardar: bool = True,
    datos: UsuarioSecundario | None = None,
    credenciales: tuple[str, str, str] | None = None,
) -> tuple[list[ResultadoPermiso], bool, dict[str, str]]:
    """Crea/actualiza el usuario, marca los 15 permisos y opcionalmente guarda."""
    datos = datos or datos_desde_env()
    page.on("dialog", lambda dialog: dialog.accept())
    asignacion, creado = abrir_o_crear_usuario(
        page,
        timeout_ms=timeout_ms,
        datos=datos,
        credenciales=credenciales,
    )
    resultados = asignar_permisos(asignacion, timeout_ms=timeout_ms)

    if not guardar:
        return resultados, creado, {}

    usuario = datos.usuario
    if not creado and all(item.ya_estaba for item in resultados):
        logger.info(
            "El usuario %s ya existe con los permisos completos; no se vuelve a guardar",
            usuario,
        )
        return resultados, creado, {}
    guardar_permisos(page, asignacion, timeout_ms=timeout_ms)
    estado = verificar_permisos(
        page, usuario, timeout_ms=timeout_ms
    )
    return resultados, creado, estado


__all__ = [
    "TIPO_DOC_DNI",
    "PERMISOS",
    "Permiso",
    "ResultadoPermiso",
    "abrir_o_crear_usuario",
    "asignar_permisos",
    "guardar_permisos",
    "provisionar_usuario_secundario",
    "verificar_permisos",
    "UsuarioSecundario",
    "UsuarioSecundarioError",
    "abrir_lista_usuarios",
    "abrir_registro_usuario",
    "datos_desde_env",
    "preparar_registro",
    "rellenar_registro",
]
