from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission

from plugins.ventas.backend.models import SalesOrder
from plugins.ventas.facturacion.backend.schemas import (
    EmitSunatRequest,
    FiscalEmissionRead,
    FiscalPublicLinks,
)
from plugins.ventas.facturacion.backend.services import artifact_archive, emissions

def _emission_read(db: Session, tenant_id: str, emission) -> FiscalEmissionRead:
    data = FiscalEmissionRead.model_validate(emission)
    links = artifact_archive.public_links_for_emission(
        db, tenant_id=tenant_id, emission_id=emission.id
    )
    return data.model_copy(update={"public_links": FiscalPublicLinks(**links)})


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
    return _emission_read(db, tenant_context.current_tenant_id, emission)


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
    link_map = artifact_archive.public_links_for_emissions(
        db,
        tenant_id=tenant_context.current_tenant_id,
        emission_ids=[item.id for item in items],
    )
    enriched = [
        FiscalEmissionRead.model_validate(item).model_copy(
            update={
                "public_links": FiscalPublicLinks(
                    **link_map.get(item.id, {"pdf": None, "xml": None, "cdr": None})
                )
            }
        )
        for item in items
    ]
    return {
        "items": enriched,
        "total": total,
        "limit": limit,
        "offset": offset,
    }
