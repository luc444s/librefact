from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class FiscalPreviewDocument(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    series: str
    number: int
    formatted_number: str
    document_type: str
    issue_date: date | None
    currency: str
    environment: str | None


class FiscalPreviewIssuer(BaseModel):
    ruc: str | None
    legal_name: str | None
    address: str | None


class FiscalPreviewCustomer(BaseModel):
    document_type: str | None
    document_number: str | None
    legal_name: str | None
    address: str | None


class FiscalPreviewItem(BaseModel):
    line: int
    description: str
    quantity: float
    unit_value: float
    subtotal: float
    igv: float
    total: float
    tax_rate: float
    tax_affectation_code: str


class FiscalPreviewTotals(BaseModel):
    taxable: float
    igv: float
    total: float
    discount: float
    currency: str


class FiscalPreviewReference(BaseModel):
    document_type: str | None
    series: str | None
    number: int | None
    formatted_number: str | None
    reason_code: str | None
    reason: str | None


class FiscalPreviewStatus(BaseModel):
    transport_status: str | None
    tax_status: str | None
    sunat_code: str | None
    sunat_description: str | None
    cdr_code: str | None
    cdr_description: str | None
    ticket: str | None


class FiscalPreviewCertificate(BaseModel):
    ruc: str | None
    legal_name: str | None
    subject: str | None
    issuer: str | None
    serial: str | None
    not_before: datetime | None
    not_after: datetime | None
    fingerprint_sha256: str | None


class FiscalPreviewAnnulment(BaseModel):
    id: str
    identifier: str
    communication_type: str
    generation_date: date | None
    sequence: int
    reason_code: str | None
    reason: str | None
    tax_status: str | None
    transport_status: str | None


class FiscalPreviewQr(BaseModel):
    payload: str
    png_base64: str


class FiscalDocumentPreviewRead(BaseModel):
    kind: Literal["invoice", "credit_note", "debit_note", "annulment"]
    document: FiscalPreviewDocument
    issuer: FiscalPreviewIssuer
    customer: FiscalPreviewCustomer
    items: list[FiscalPreviewItem]
    totals: FiscalPreviewTotals
    reference: FiscalPreviewReference | None = None
    status: FiscalPreviewStatus
    certificate: FiscalPreviewCertificate | None = None
    annulment: FiscalPreviewAnnulment | None = None
    qr: FiscalPreviewQr | None = None
