from __future__ import annotations

from systutor.sdk import PluginContext

from plugins.ventas.backend.router import router
from plugins.ventas.facturacion.backend.routers.emissions import router as emissions_router
from plugins.ventas.facturacion.backend.credit_notes import router as credit_notes_router
from plugins.ventas.facturacion.backend.debit_notes import router as debit_notes_router

VENTAS_PERMISSIONS = [
    "ventas.customer.read",
    "ventas.customer.manage",
    "ventas.order.read",
    "ventas.order.create",
    "ventas.order.manage",
]
VENTAS_EVENTS = [
    "ventas.order.created",
    "ventas.order.status_changed",
    "ventas.order.confirmed",
    "ventas.order.dispatched",
    "ventas.order.cancelled",
    "ventas.order.closed",
]


def register(context: PluginContext) -> None:
    context.register_router(router)
    context.register_router(emissions_router)
    context.register_router(credit_notes_router)
    context.register_router(debit_notes_router)
    context.register_permissions(VENTAS_PERMISSIONS)
    context.register_events(VENTAS_EVENTS)
