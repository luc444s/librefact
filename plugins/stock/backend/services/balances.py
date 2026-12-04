from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from systutor.kernel.tenants.models import Branch

from plugins.stock.backend.models import StockBalance, StockConfig, StockLedger
from plugins.stock.backend.schemas import (
    StockBalancePageRead,
    StockBalanceRead,
    StockConfigRead,
    StockLedgerRead,
)
from plugins.stock.backend.services.catalog import Product, require_product, require_warehouse


def _opaque_product(*, tenant_id: str, product_id: str) -> Product:
    """Product ids are opaque after the catalog removal (A.SPEC 0051)."""
    return Product(id=product_id, tenant_id=tenant_id)


def _as_float(value: Decimal | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _build_balance_read(*, balance, product, warehouse, config) -> StockBalanceRead:
    quantity = _as_float(getattr(balance, "quantity", 0)) or 0.0
    reserved_quantity = _as_float(getattr(balance, "reserved_quantity", 0)) or 0.0
    total_cost = _as_float(getattr(balance, "total_cost", 0))
    allow_negative_stock = bool(getattr(balance, "allow_negative_stock", False))

    available = quantity - reserved_quantity
    unit_cost = None
    if quantity > 0 and total_cost is not None:
        unit_cost = round(total_cost / quantity, 4)

    min_quantity = _as_float(getattr(config, "min_quantity", None))
    max_quantity = _as_float(getattr(config, "max_quantity", None))
    return StockBalanceRead(
        id=getattr(balance, "id", None),
        tenant_id=product.tenant_id,
        product_id=product.id,
        product_sku=product.sku,
        product_name=product.name,
        warehouse_id=warehouse.id,
        warehouse_code=warehouse.code,
        warehouse_name=warehouse.name,
        quantity=quantity,
        reserved_quantity=reserved_quantity,
        available_quantity=available,
        total_cost=total_cost,
        unit_cost=unit_cost,
        allow_negative_stock=allow_negative_stock,
        min_quantity=min_quantity,
        max_quantity=max_quantity,
        is_below_min=min_quantity is not None and quantity < min_quantity,
        updated_by=getattr(balance, "updated_by", None),
        updated_at=getattr(balance, "updated_at", None),
    )


def _ensure_catalog_balances(
    db: Session,
    *,
    tenant_id: str,
    warehouse_id: str | None,
    allowed_warehouse_ids: tuple[str, ...] | None,
) -> None:
    """No catalog exists after A.SPEC 0051; there is nothing to materialize.

    Balances are created explicitly through ``ensure_balances_for_product``
    using opaque product ids, not by scanning a removed catalog table.
    """
    return


def list_balances(
    db: Session,
    *,
    tenant_id: str,
    q: str | None,
    product_id: str | None,
    warehouse_id: str | None,
    below_min_only: bool,
    allowed_warehouse_ids: tuple[str, ...] | None,
    limit: int,
    offset: int,
    ensure_catalog: bool = True,
) -> StockBalancePageRead:
    if ensure_catalog:
        _ensure_catalog_balances(
            db,
            tenant_id=tenant_id,
            warehouse_id=warehouse_id,
            allowed_warehouse_ids=allowed_warehouse_ids,
        )
    stmt = (
        select(StockBalance, Branch, StockConfig)
        .join(Branch, Branch.id == StockBalance.warehouse_id)
        .outerjoin(
            StockConfig,
            (StockConfig.tenant_id == StockBalance.tenant_id)
            & (StockConfig.product_id == StockBalance.product_id)
            & (StockConfig.warehouse_id == StockBalance.warehouse_id),
        )
        .where(
            StockBalance.tenant_id == tenant_id,
        )
    )
    if q:
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                StockBalance.product_id.ilike(term),
                Branch.name.ilike(term),
                Branch.code.ilike(term),
            )
        )
    if product_id:
        stmt = stmt.where(StockBalance.product_id == product_id)
    if warehouse_id:
        stmt = stmt.where(StockBalance.warehouse_id == warehouse_id)
    if allowed_warehouse_ids is not None:
        stmt = stmt.where(StockBalance.warehouse_id.in_(allowed_warehouse_ids))
    if below_min_only:
        stmt = stmt.where(
            StockConfig.is_active.is_(True),
            StockConfig.min_quantity.is_not(None),
            StockBalance.quantity < StockConfig.min_quantity,
        )

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(
        stmt.order_by(StockBalance.product_id.asc(), Branch.name.asc())
        .offset(offset)
        .limit(limit)
    ).all()
    return StockBalancePageRead(
        items=[
            _build_balance_read(
                balance=balance,
                product=_opaque_product(
                    tenant_id=balance.tenant_id, product_id=balance.product_id
                ),
                warehouse=warehouse,
                config=config,
            )
            for balance, warehouse, config in rows
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def list_product_balances(
    db: Session,
    *,
    tenant_id: str,
    product_id: str,
    allowed_warehouse_ids: tuple[str, ...] | None,
) -> list[StockBalanceRead]:
    product = require_product(db, tenant_id=tenant_id, product_id=product_id)
    stmt = (
        select(StockBalance, Branch, StockConfig)
        .join(Branch, Branch.id == StockBalance.warehouse_id)
        .outerjoin(
            StockConfig,
            (StockConfig.tenant_id == StockBalance.tenant_id)
            & (StockConfig.product_id == StockBalance.product_id)
            & (StockConfig.warehouse_id == StockBalance.warehouse_id),
        )
        .where(
            StockBalance.tenant_id == tenant_id,
            StockBalance.product_id == product_id,
        )
        .order_by(Branch.name.asc())
    )
    if allowed_warehouse_ids is not None:
        stmt = stmt.where(StockBalance.warehouse_id.in_(allowed_warehouse_ids))
    rows = db.execute(stmt).all()
    return [
        _build_balance_read(balance=balance, product=product, warehouse=warehouse, config=config)
        for balance, warehouse, config in rows
    ]


def get_balance_detail(
    db: Session,
    *,
    tenant_id: str,
    product_id: str,
    warehouse_id: str,
) -> StockBalanceRead:
    product = require_product(db, tenant_id=tenant_id, product_id=product_id)
    warehouse = require_warehouse(db, tenant_id=tenant_id, warehouse_id=warehouse_id)
    row = db.execute(
        select(StockBalance, StockConfig)
        .outerjoin(
            StockConfig,
            (StockConfig.tenant_id == tenant_id)
            & (StockConfig.product_id == product_id)
            & (StockConfig.warehouse_id == warehouse_id),
        )
        .where(
            StockBalance.tenant_id == tenant_id,
            StockBalance.product_id == product_id,
            StockBalance.warehouse_id == warehouse_id,
        )
    ).first()
    if row is None:
        config = db.scalar(
            select(StockConfig).where(
                StockConfig.tenant_id == tenant_id,
                StockConfig.product_id == product_id,
                StockConfig.warehouse_id == warehouse_id,
            )
        )
        return _build_balance_read(
            balance=None, product=product, warehouse=warehouse, config=config
        )
    balance, config = row
    return _build_balance_read(
        balance=balance,
        product=product,
        warehouse=warehouse,
        config=config,
    )


def list_ledger_entries(
    db: Session,
    *,
    tenant_id: str,
    product_id: str,
    warehouse_id: str | None,
    operation: str | None,
    allowed_warehouse_ids: tuple[str, ...] | None,
    limit: int,
    offset: int,
) -> list[StockLedgerRead]:
    product = require_product(db, tenant_id=tenant_id, product_id=product_id)
    stmt = (
        select(StockLedger, Branch)
        .join(Branch, Branch.id == StockLedger.warehouse_id)
        .where(
            StockLedger.tenant_id == tenant_id,
            StockLedger.product_id == product_id,
        )
    )
    if warehouse_id is not None:
        require_warehouse(db, tenant_id=tenant_id, warehouse_id=warehouse_id)
        stmt = stmt.where(StockLedger.warehouse_id == warehouse_id)
    if allowed_warehouse_ids is not None:
        stmt = stmt.where(StockLedger.warehouse_id.in_(allowed_warehouse_ids))
    if operation is not None:
        stmt = stmt.where(StockLedger.operation == operation)
    rows = db.execute(
        stmt.order_by(StockLedger.created_at.desc(), StockLedger.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [
        StockLedgerRead(
            id=ledger.id,
            tenant_id=ledger.tenant_id,
            product_id=ledger.product_id,
            product_sku=product.sku,
            product_name=product.name,
            warehouse_id=ledger.warehouse_id,
            warehouse_code=warehouse.code,
            warehouse_name=warehouse.name,
            operation=ledger.operation,
            quantity=_as_float(ledger.quantity) or 0.0,
            balance_after=_as_float(ledger.balance_after) or 0.0,
            unit_cost=_as_float(ledger.unit_cost),
            total_cost=_as_float(ledger.total_cost),
            cost_after=_as_float(ledger.cost_after),
            source=ledger.source,
            reference_type=ledger.reference_type,
            reference_id=ledger.reference_id,
            notes=ledger.notes,
            created_by=ledger.created_by,
            created_at=ledger.created_at,
        )
        for ledger, warehouse in rows
    ]


def list_configs(
    db: Session,
    *,
    tenant_id: str,
    product_id: str | None,
    warehouse_id: str | None,
    allowed_warehouse_ids: tuple[str, ...] | None,
) -> list[StockConfigRead]:
    stmt = (
        select(StockConfig, Branch)
        .join(Branch, Branch.id == StockConfig.warehouse_id)
        .where(StockConfig.tenant_id == tenant_id)
        .order_by(StockConfig.product_id.asc(), Branch.name.asc())
    )
    if product_id:
        stmt = stmt.where(StockConfig.product_id == product_id)
    if warehouse_id:
        stmt = stmt.where(StockConfig.warehouse_id == warehouse_id)
    if allowed_warehouse_ids is not None:
        stmt = stmt.where(StockConfig.warehouse_id.in_(allowed_warehouse_ids))
    rows = db.execute(stmt).all()
    return [
        StockConfigRead(
            id=config.id,
            tenant_id=config.tenant_id,
            product_id=config.product_id,
            product_sku=_opaque_product(
                tenant_id=config.tenant_id, product_id=config.product_id
            ).sku,
            product_name=_opaque_product(
                tenant_id=config.tenant_id, product_id=config.product_id
            ).name,
            warehouse_id=config.warehouse_id,
            warehouse_code=warehouse.code,
            warehouse_name=warehouse.name,
            min_quantity=_as_float(config.min_quantity) or 0.0,
            max_quantity=_as_float(config.max_quantity),
            allow_negative_stock=config.allow_negative_stock,
            is_active=config.is_active,
            updated_at=config.updated_at,
            updated_by=config.updated_by,
        )
        for config, warehouse in rows
    ]


def list_global_ledger(
    db: Session,
    *,
    tenant_id: str,
    product_id: str | None,
    warehouse_id: str | None,
    operation: str | None,
    allowed_warehouse_ids: tuple[str, ...] | None,
    limit: int,
    offset: int,
) -> list[StockLedgerRead]:
    stmt = (
        select(StockLedger, Branch)
        .join(Branch, Branch.id == StockLedger.warehouse_id)
        .where(
            StockLedger.tenant_id == tenant_id,
        )
    )
    if product_id is not None:
        stmt = stmt.where(StockLedger.product_id == product_id)
    if warehouse_id is not None:
        require_warehouse(db, tenant_id=tenant_id, warehouse_id=warehouse_id)
        stmt = stmt.where(StockLedger.warehouse_id == warehouse_id)
    if allowed_warehouse_ids is not None:
        stmt = stmt.where(StockLedger.warehouse_id.in_(allowed_warehouse_ids))
    if operation is not None:
        stmt = stmt.where(StockLedger.operation == operation)
    rows = db.execute(
        stmt.order_by(StockLedger.created_at.desc(), StockLedger.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [
        StockLedgerRead(
            id=ledger.id,
            tenant_id=ledger.tenant_id,
            product_id=ledger.product_id,
            product_sku=_opaque_product(
                tenant_id=ledger.tenant_id, product_id=ledger.product_id
            ).sku,
            product_name=_opaque_product(
                tenant_id=ledger.tenant_id, product_id=ledger.product_id
            ).name,
            warehouse_id=ledger.warehouse_id,
            warehouse_code=warehouse.code,
            warehouse_name=warehouse.name,
            operation=ledger.operation,
            quantity=_as_float(ledger.quantity) or 0.0,
            balance_after=_as_float(ledger.balance_after) or 0.0,
            unit_cost=_as_float(ledger.unit_cost),
            total_cost=_as_float(ledger.total_cost),
            cost_after=_as_float(ledger.cost_after),
            source=ledger.source,
            reference_type=ledger.reference_type,
            reference_id=ledger.reference_id,
            notes=ledger.notes,
            created_by=ledger.created_by,
            created_at=ledger.created_at,
        )
        for ledger, warehouse in rows
    ]


def ensure_balances_for_product(
    db: Session,
    *,
    tenant_id: str,
    product_id: str,
) -> int:
    """Crea el contador de stock en 0 del producto en TODOS los almacenes activos.

    Regla de negocio: todo producto del sistema tiene su balance en cada
    almacén (0 si no hay stock), sin excepción.
    """
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import and_
    from systutor.kernel.auth.models import User

    warehouses = list(
        db.scalars(
            select(Branch).where(
                and_(
                    Branch.tenant_id == tenant_id,
                    Branch.is_active.is_(True),
                )
            )
        )
    )
    if not warehouses:
        return 0
    existing: set[str] = set(
        db.scalars(
            select(StockBalance.warehouse_id).where(
                StockBalance.tenant_id == tenant_id,
                StockBalance.product_id == product_id,
            )
        ).all()
    )
    updated_by = db.scalar(select(User.id).order_by(User.created_at).limit(1))
    now = datetime.now(UTC)
    created = 0
    for warehouse in warehouses:
        if warehouse.id in existing:
            continue
        existing.add(warehouse.id)
        db.add(
            StockBalance(
                id=str(uuid4()),
                tenant_id=tenant_id,
                product_id=product_id,
                warehouse_id=warehouse.id,
                quantity=0,
                reserved_quantity=0,
                total_cost=0,
                updated_at=now,
                updated_by=updated_by,
            )
        )
        created += 1
    db.flush()
    return created
