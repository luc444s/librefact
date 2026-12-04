from fastapi import APIRouter

from plugins.ventas.backend.routers.orders import router as orders_router
from plugins.ventas.backend.routers.reports import router as reports_router
from plugins.ventas.facturacion.backend.routers.orders import router as orders_emissions_router

router = APIRouter()
router.include_router(orders_router)
router.include_router(orders_emissions_router)
router.include_router(reports_router)
