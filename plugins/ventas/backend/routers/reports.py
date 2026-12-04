from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.orm import Session
from systutor.kernel.tenants.context import TenantContext

from plugins.ventas.backend.routers.common import DB_SESSION, REQUIRE_ORDER_READ, TENANT_CONTEXT
from plugins.ventas.backend.schemas.reports import SalesOrdersReportRead
from plugins.ventas.backend.services import reports

router = APIRouter(prefix="/reports", tags=["ventas"])


@router.get("/orders", response_model=SalesOrdersReportRead, dependencies=[REQUIRE_ORDER_READ])
def get_sales_orders_report_endpoint(
    report_from: datetime = Query(alias="from"),
    report_to: datetime = Query(alias="to"),
    db: Session = DB_SESSION,
    tenant_context: TenantContext = TENANT_CONTEXT,
) -> SalesOrdersReportRead:
    if report_to < report_from:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rango inválido")
    return SalesOrdersReportRead.model_validate(
        reports.get_sales_orders_report(
            db,
            tenant_id=tenant_context.current_tenant_id,
            start=report_from,
            end=report_to,
        )
    )
