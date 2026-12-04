from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field


class AnnulmentCreate(BaseModel):
    original_document_id: str
    reason: str = Field(min_length=1, max_length=500)
    reason_code: str = Field(default="01", min_length=1, max_length=8)
    correlation_id: str | None = None


class AnnulmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_document_id: str
    issuer_ruc: str
    environment: str
    communication_type: str
    generation_date: date
    sequence: int
    identifier: str
    transport_status: str
    tax_status: str
    ticket: str | None
    xml_hash: str | None
    cdr_hash: str | None
    cdr_code: str | None
    correlation_id: str
    created_at: datetime


class ArtifactRead(BaseModel):
    kind: str
    sha256: str
    content_base64: str
