from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class SalesReportSummaryRead(BaseModel):
    total_amount: float
    order_count: int
    line_count: int


class SalesReportProductRead(BaseModel):
    product_id: str
    sku: str | None
    name: str | None
    quantity: float
    amount: float


class SalesReportOrderRead(BaseModel):
    order_id: str
    created_at: datetime
    party_name: str | None
    status: str
    amount: float
    counts_towards_total: bool
    document_full_number: str | None = None


class SalesOrdersReportRead(BaseModel):
    summary: SalesReportSummaryRead
    products: list[SalesReportProductRead]
    orders: list[SalesReportOrderRead]
