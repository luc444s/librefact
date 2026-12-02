from __future__ import annotations

from systutor.sdk import PluginContext

from plugins.configuracion.backend.certificate_router import certificate_router
from plugins.configuracion.backend.gre_credential_router import gre_credential_router
from plugins.configuracion.backend.router import router

CONFIGURACION_PERMISSIONS = [
    "configuracion.document_series.read",
    "configuracion.document_series.manage",
    "configuracion.certificate.read",
    "configuracion.certificate.manage",
    "configuracion.gre_credentials.read",
    "configuracion.gre_credentials.manage",
]


def register(context: PluginContext) -> None:
    context.register_router(router)
    context.register_router(certificate_router)
    context.register_router(gre_credential_router)
    context.register_permissions(CONFIGURACION_PERMISSIONS)
    context.register_events([])
