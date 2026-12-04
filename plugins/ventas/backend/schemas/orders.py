from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SalesOrderItemCreateRequest(BaseModel):
    product_id: str | None = None
    product_code: str | None = Field(default=None, max_length=50)
    sunat_product_code: str | None = Field(default=None, max_length=20)
    sunat_product_scheme: str | None = Field(default=None, max_length=20)
    description: str = Field(min_length=1, max_length=255)
    unit_code: str = Field(default="NIU", min_length=1, max_length=10)
    unit_scheme: str | None = Field(default=None, max_length=20)
    quantity: float = Field(gt=0)
    unit_value: float | None = Field(default=None, ge=0)
    unit_price: float = Field(ge=0)
    discount_amount: float = Field(default=0, ge=0)
    tax_affectation_code: str = Field(default="10", min_length=1, max_length=4)
    subtotal: float | None = Field(default=None, ge=0)
    tax_amount: float | None = Field(default=None, ge=0)
    line_total: float | None = Field(default=None, gt=0)
    tax_rate: float = Field(default=18, ge=0)


class SalesOrderCreateRequest(BaseModel):
    document_type: Literal["FACTURA", "BOLETA", "NOTA_VENTA"] = "FACTURA"
    customer_id: str | None = None
    customer_name: str | None = None
    customer_document_type: str | None = None
    customer_document_number: str | None = None
    customer_address: str | None = None
    expected_date: date | None = None
    notes: str | None = None
    items: list[SalesOrderItemCreateRequest] = Field(min_length=1)


class SalesOrderUpdateRequest(BaseModel):
    document_type: Literal["FACTURA", "BOLETA", "NOTA_VENTA"] | None = None
    customer_id: str | None = None
    customer_name: str | None = None
    customer_document_type: str | None = None
    customer_document_number: str | None = None
    customer_address: str | None = None
    expected_date: date | None = None
    notes: str | None = None
    items: list[SalesOrderItemCreateRequest] | None = None


class SalesOrderCustomerRead(BaseModel):
    id: str
    name: str | None


class SalesOrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str | None
    product_code: str | None
    sunat_product_code: str | None
    sunat_product_scheme: str | None
    description: str
    unit_code: str
    unit_scheme: str | None
    quantity: float
    unit_value: float
    unit_price: float
    discount_amount: float
    tax_affectation_code: str
    subtotal: float
    tax_amount: float
    line_total: float
    tax_rate: float
    dispatched_qty: float


class SalesOrderEventRead(BaseModel):
    id: str
    from_status: str | None
    to_status: str
    reason: str | None
    user_id: str | None
    created_at: datetime


class SalesOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer: SalesOrderCustomerRead | None
    document_type: str
    customer_name: str | None
    customer_document_type: str | None
    customer_document_number: str | None
    customer_address: str | None
    status: str
    order_date: date
    expected_date: date | None
    notes: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime
    document_series_id: str | None = None
    document_series: str | None = None
    document_number: int | None = None
    document_full_number: str | None = None
    total_amount: float = 0


class SalesOrderDetailRead(SalesOrderRead):
    items: list[SalesOrderItemRead]
    events: list[SalesOrderEventRead] = []


class SalesOrderPageRead(BaseModel):
    items: list[SalesOrderRead]
    total: int
    limit: int
    offset: int


class CancelOrderRequest(BaseModel):
    reason: str | None = None


class DispatchOrderRequest(BaseModel):
    reason: str | None = None


class CloseOrderRequest(BaseModel):
    reason: str = Field(min_length=1)
