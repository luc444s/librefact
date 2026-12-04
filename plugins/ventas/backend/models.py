from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from systutor.core.database import Base


def _new_uuid() -> str:
    return str(uuid4())


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SalesOrder(Base):
    __tablename__ = "ventas_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    customer_id: Mapped[str | None] = mapped_column(
        ForeignKey("crm_customers.id"), nullable=True, index=True
    )
    document_type: Mapped[str] = mapped_column(String(20), nullable=False, default="FACTURA")
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_document_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    customer_document_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    customer_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT", index=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today, index=True)
    expected_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_series_id: Mapped[str | None] = mapped_column(
        ForeignKey("cfg_document_series.id"), nullable=True
    )
    document_series: Mapped[str | None] = mapped_column(String(4), nullable=True)
    document_number: Mapped[int | None] = mapped_column(nullable=True)
    document_full_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    items: Mapped[list[SalesOrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    events: Mapped[list[SalesOrderEvent]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class SalesOrderEvent(Base):
    __tablename__ = "ventas_order_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    order_id: Mapped[str] = mapped_column(
        ForeignKey("ventas_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    order: Mapped[SalesOrder] = relationship(back_populates="events")


class SalesOrderItem(Base):
    __tablename__ = "ventas_order_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    order_id: Mapped[str] = mapped_column(
        ForeignKey("ventas_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    product_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sunat_product_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sunat_product_scheme: Mapped[str | None] = mapped_column(String(20), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(10), nullable=False, default="NIU")
    unit_scheme: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    unit_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    discount_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    tax_affectation_code: Mapped[str] = mapped_column(String(4), nullable=False, default="10")
    subtotal: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    tax_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    tax_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=18)
    dispatched_qty: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)

    order: Mapped[SalesOrder] = relationship(back_populates="items")
