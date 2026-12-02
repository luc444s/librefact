from __future__ import annotations

from systutor.sdk import PluginContext

from plugins.gre.backend.router import router

GRE_PERMISSIONS = [
    "gre.series.read",
    "gre.series.manage",
    "gre.despatch.read",
    "gre.despatch.manage",
]


def register(context: PluginContext) -> None:
    context.register_router(router)
    context.register_permissions(GRE_PERMISSIONS)
    context.register_events([])
