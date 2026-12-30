from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FiscalPublicLinks(BaseModel):
    pdf: str | None = None
    xml: str | None = None
    cdr: str | None = None


class FiscalEmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    document_type: str
    document_series: str
    document_number: int
    status: Literal["PENDING", "SENDING", "ACCEPTED", "REJECTED", "ERROR", "UNKNOWN"]
    environment: str | None
    total: float = 0
    sunat_code: str | None
    sunat_description: str | None
    sunat_notes: str | None
    sunat_error_code: str | None
    sunat_error_message: str | None
    xml_filename: str | None
    xml_signed_hash: str | None
    xml_path: str | None
    xml_size: int | None
    xml_saved_at: datetime | None
    cdr_zip_path: str | None
    cdr_zip_hash: str | None
    cdr_zip_size: int | None
    cdr_response_code: str | None
    cdr_description: str | None
    cdr_observations_json: str | None
    cdr_saved_at: datetime | None
    attempt_count: int
    last_attempt_at: datetime | None
    created_at: datetime
    updated_at: datetime
    public_links: FiscalPublicLinks = Field(default_factory=FiscalPublicLinks)


class FiscalEmissionPageRead(BaseModel):
    items: list[FiscalEmissionRead]
    total: int
    limit: int
    offset: int


class EmitSunatRequest(BaseModel):
    pass


class RetryEmissionRequest(BaseModel):
    pass
