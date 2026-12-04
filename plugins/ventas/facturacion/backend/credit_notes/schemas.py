from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CreditNoteLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_item_id: str = Field(min_length=1, max_length=36)
    quantity: Decimal | None = Field(default=None, gt=0)
    amount: Decimal | None = Field(default=None, gt=0)


class DescriptionCorrectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_item_id: str = Field(min_length=1, max_length=36)
    description: str = Field(min_length=1, max_length=500)


class PaymentInstallmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    amount: Decimal = Field(gt=0)
    due_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class PaymentTermsCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installments: list[PaymentInstallmentCreate] = Field(min_length=1)


class CreditNoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    affected_document_id: str = Field(min_length=1, max_length=36)
    series: str = Field(pattern=r"^[A-Z0-9]{1,4}$")
    reason_code: str = Field(default="01", pattern=r"^(0[1-7]|09|13)$")
    reason: str = Field(min_length=3, max_length=500)
    amount: Decimal | None = Field(default=None, gt=0)
    percentage: Decimal | None = Field(default=None, gt=0, le=100)
    lines: list[CreditNoteLineCreate] | None = None
    description_corrections: list[DescriptionCorrectionCreate] | None = None
    payment_terms: PaymentTermsCreate | None = None


class CreditNoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    affected_emission_id: str
    environment: str
    document_type: str
    series: str
    number: int
    currency: str
    reason_code: str
    reason: str
    total: float
    mechanism: str | None = None
    catalog_version: str | None = None
    monetary_effect: Decimal | None = None
    taxable_effect: Decimal | None = None
    igv_effect: Decimal | None = None
    transport_status: str
    tax_status: str
    cdr_code: str | None
    xml_hash: str | None
    pdf_hash: str | None
    cdr_hash: str | None
    has_xml: bool
    has_pdf: bool
    has_cdr: bool
    created_at: datetime


class ArtifactRead(BaseModel):
    filename: str
    mime_type: str
    content_base64: str
