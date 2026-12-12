from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Recipient(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: str = Field(min_length=1, max_length=1)
    doc_number: str = Field(pattern=r"^[0-9A-Za-z]{8,15}$")
    name: str = Field(min_length=1, max_length=200)


class Party(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: str = Field(min_length=1, max_length=1)
    doc_number: str = Field(pattern=r"^[0-9A-Za-z]{8,15}$")
    name: str = Field(min_length=1, max_length=250)


class Carrier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mtc: str | None = Field(default=None, max_length=50)
    authorization: str | None = Field(default=None, max_length=50)
    authorization_entity: str | None = Field(default=None, max_length=2)


class Vehicle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plate: str = Field(pattern=r"^[A-Z0-9]{6,8}$")
    circulation: str | None = Field(default=None, max_length=50)
    authorization: str | None = Field(default=None, max_length=50)
    authorization_entity: str | None = Field(default=None, max_length=2)


class Driver(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: str = Field(default="1", min_length=1, max_length=1)
    doc_number: str = Field(pattern=r"^[0-9A-Za-z]{8,15}$")
    first_name: str = Field(min_length=1, max_length=100)
    family_name: str = Field(min_length=1, max_length=100)
    license: str = Field(pattern=r"^[A-Z0-9]{9,10}$")


class RelatedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str = Field(min_length=1, max_length=20)
    type: str = Field(min_length=1, max_length=2)
    type_description: str = Field(default="", max_length=100)
    issuer_ruc: str | None = Field(default=None, pattern=r"^[0-9]{11}$")


class Direction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ubigeo: str = Field(pattern=r"^[0-9]{6}$")
    address: str = Field(default="", max_length=200)
    cod_local: str | None = Field(default=None, max_length=20)
    issuer_ruc: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class Shipment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_code: str = Field(min_length=1, max_length=2)
    transfer_mode: str = Field(min_length=1, max_length=2)
    transfer_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}")
    weight_total: float = Field(gt=0)
    weight_unit: str = Field(min_length=1, max_length=3)
    departure: Direction
    arrival: Direction
    description: str | None = Field(default=None, max_length=200)
    weight_support: str | None = Field(default=None, max_length=200)
    packages: int | None = Field(default=None, ge=1)
    delivery_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}")
    indicators: list[str] = Field(default_factory=list, max_length=10)


class DespatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1, max_length=500)
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=3)
    gtin: str | None = Field(default=None, pattern=r"^[0-9]{8,14}$")
    sunat_code: str | None = Field(default=None, max_length=20)
    tariff_code: str | None = Field(default=None, pattern=r"^[0-9]{10}$")
    normalized_good: bool = False


class DespatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment: str = Field(pattern=r"^(?i:beta|production|local_mock|nubefact_sandbox|sunat_production)$")
    document_type: str = Field(default="09", pattern=r"^(09|31)$")
    series: str = Field(pattern=r"^[TV][0-9]{3}$")
    issue_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    issuer_name: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=250)
    recipient: Recipient
    sender: Party | None = None
    subcontractor: Party | None = None
    payer: Party | None = None
    carrier: Carrier | None = None
    vehicle: Vehicle | None = None
    secondary_vehicles: list[Vehicle] = Field(default_factory=list, max_length=2)
    driver: Driver | None = None
    secondary_drivers: list[Driver] = Field(default_factory=list, max_length=2)
    related_documents: list[RelatedDocument] = Field(default_factory=list, max_length=50)
    annotation: str | None = Field(default=None, min_length=3, max_length=500)
    shipment: Shipment
    items: list[DespatchItem] = Field(min_length=1, max_length=100)
    emit: bool = False


class SeriesCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment: str = Field(pattern=r"^(?i:beta|production|local_mock|nubefact_sandbox|sunat_production)$")
    document_type: str = Field(pattern=r"^(09|31)$")
    series: str = Field(pattern=r"^[TV][0-9]{3}$")
    next_number: int | None = Field(default=None, ge=1)
    enabled: bool = True


class SeriesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    environment: str
    issuer_ruc: str
    document_type: str
    series: str
    next_number: int
    enabled: bool
    created_at: datetime
    updated_at: datetime


class DespatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    environment: str
    issuer_ruc: str
    document_type: str
    series: str
    number: int
    doc_status: str
    transport_status: str
    tax_status: str
    ticket: str | None
    attempt_count: int
    xml_hash: str | None
    zip_hash: str | None
    cdr_hash: str | None
    cdr_code: str | None
    cdr_description: str | None
    has_xml: bool
    has_zip: bool
    has_cdr: bool
    created_at: datetime
    updated_at: datetime


class GrePreviewRead(BaseModel):
    """Read-only view of a GRE: persisted document plus its internal snapshot."""

    document: DespatchRead
    guide: dict[str, Any]


class ArtifactRead(BaseModel):
    filename: str
    mime_type: str
    content_base64: str


class GreConfigRead(BaseModel):
    environment: str
