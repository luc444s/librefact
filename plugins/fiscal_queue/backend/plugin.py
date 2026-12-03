from __future__ import annotations

from systutor.sdk import PluginContext

from plugins.fiscal_queue.backend.router import admin_router, router


def register(context: PluginContext) -> None:
    """Register internal fiscal queue routes.

    These routes are infrastructure endpoints authenticated with a service
    token; they are not user-facing fiscal operations.
    """
    context.register_router(router)
    context.register_router(admin_router)
    context.register_permissions(["fiscal_queue.jobs.manage"])
    context.register_events([])
