from systutor.sdk import PluginContext

from plugins.nubefact_compat.backend.router import admin_router, documents_router, public_router


def register(context: PluginContext) -> None:
    context.register_router(admin_router)
    context.register_router(documents_router)
    context.register_router(public_router, absolute=True)
    context.register_permissions(["nubefact_compat.credentials.manage"])
