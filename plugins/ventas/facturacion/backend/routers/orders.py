from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission

from plugins.ventas.backend.models import SalesOrder
from plugins.ventas.facturacion.backend.schemas import (
    EmitSunatRequest,
    FiscalEmissionRead,
)
from plugins.ventas.facturacion.backend.services import emissions

router = APIRouter(prefix="/orders", tags=["ventas"])

DB_SESSION = Depends(get_db_session)
TENANT_CONTEXT = Depends(get_current_tenant_context)
REQUIRE_ORDER_READ = Depends(require_permission("ventas.order.read"))
REQUIRE_ORDER_MANAGE = Depends(require_permission("ventas.order.manage"))


@router.post("/{order_id}/emit-sunat", response_model=FiscalEmissionRead, dependencies=[REQUIRE_ORDER_MANAGE])
def emit_sunat_endpoint(
    order_id: str,
    payload: EmitSunatRequest | None = None,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
) -> FiscalEmissionRead:
    try:
        emission = emissions.emit_order(
            db, tenant_id=tenant_context.current_tenant_id, order_id=order_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return FiscalEmissionRead.model_validate(emission)


@router.get("/{order_id}/emissions", dependencies=[REQUIRE_ORDER_READ])
def list_order_emissions_endpoint(
    order_id: str,
    db: Session = DB_SESSION,
    tenant_context=Depends(get_current_tenant_context),
    limit: int = 20,
    offset: int = 0,
) -> dict:
    order = db.query(SalesOrder).filter(
        SalesOrder.id == order_id,
        SalesOrder.tenant_id == tenant_context.current_tenant_id,
    ).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")

    items, total = emissions.list_emissions_for_order(
        db, tenant_id=tenant_context.current_tenant_id, order_id=order_id,
        limit=limit, offset=offset,
    )
    return {
        "items": [FiscalEmissionRead.model_validate(e) for e in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
