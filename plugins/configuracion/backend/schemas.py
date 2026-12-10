from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentType = Literal["FACTURA", "BOLETA", "NOTA_VENTA", "NOTA_CREDITO", "NOTA_DEBITO"]


def _validate_series(document_type: str, series: str) -> str:
    value = series.strip().upper()
    prefixes = {"FACTURA": ("F",), "BOLETA": ("B",), "NOTA_VENTA": ("N",), "NOTA_CREDITO": ("F", "B"), "NOTA_DEBITO": ("F", "B")}
    allowed = prefixes[document_type]
    if len(value) != 4 or not value.startswith(allowed) or not value[1:].isdigit():
        raise ValueError(f"{document_type} series must match {' or '.join(prefix + '###' for prefix in allowed)}")
    return value


class DocumentSeriesCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: DocumentType
    series: str = Field(min_length=1, max_length=10)
    initial_number: int = Field(ge=1)
    branch_id: str | None = None
    is_default: bool = False
    is_active: bool = True

    @field_validator("series")
    @classmethod
    def normalize_series(cls, value: str) -> str:
        return value.strip().upper()

    def validated_series(self) -> str:
        return _validate_series(self.document_type, self.series)


class DocumentSeriesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: str | None = None
    is_default: bool | None = None
    is_active: bool | None = None


class DocumentSeriesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    branch_id: str | None
    document_type: str
    series: str
    initial_number: int
    next_number: int
    is_default: bool
    is_active: bool
    created_by: str
    created_at: datetime
    updated_at: datetime


class FiscalEnvironmentWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment: Literal["BETA", "PRODUCTION"]
    confirm_production: bool = False


class FiscalEnvironmentEndpoints(BaseModel):
    emission: str
    consult: str


class FiscalEnvironmentRead(BaseModel):
    environment: Literal["BETA", "PRODUCTION"]
    endpoint: str
    consult_endpoint: str
    endpoints: dict[str, FiscalEnvironmentEndpoints]
    production_allowed: bool
    production_confirmed_at: datetime | None
    certificate_configured: bool
    gre_credentials_configured: bool
    updated_at: datetime
