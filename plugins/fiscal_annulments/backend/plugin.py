from systutor.sdk import PluginContext
from plugins.fiscal_annulments.backend.router import router


def register(context: PluginContext) -> None:
    context.register_router(router)
    context.register_permissions(
        ["fiscal_annulments.documents.read", "fiscal_annulments.documents.manage"]
    )
    context.register_events([])
