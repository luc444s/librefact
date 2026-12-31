from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from systutor.core.database import Base


def _new_uuid() -> str:
    return str(uuid4())


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_public_token() -> str:
    """Opaque 128-bit token used in public artifact URLs."""
    return secrets.token_hex(16)


class FiscalEmission(Base):
    __tablename__ = "fiscal_emissions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "document_series", "document_number", name="uq_fiscal_emissions_series_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("ventas_orders.id"), nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    document_series: Mapped[str] = mapped_column(String(4), nullable=False)
    document_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", index=True)
    environment: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    issuer_ruc: Mapped[str | None] = mapped_column(String(11), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)

    sunat_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sunat_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    sunat_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sunat_error_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sunat_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    xml_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    xml_signed_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    xml_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    xml_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    xml_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cdr_zip_base64: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_zip_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_zip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cdr_zip_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cdr_response_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cdr_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_observations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    request_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    @property
    def total(self) -> float:
        """Total del comprobante, derivado del payload fiscal persistido."""
        if not self.request_payload:
            return 0.0
        try:
            payload = json.loads(self.request_payload)
        except (TypeError, ValueError):
            return 0.0
        totals = payload.get("totals") if isinstance(payload, dict) else None
        value = totals.get("total") if isinstance(totals, dict) else None
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0


class FiscalCreditNote(Base):
    """Independent, immutable fiscal document; never an ERP sales order."""

    __tablename__ = "fiscal_credit_notes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "environment", "issuer_ruc", "series", "number", name="uq_credit_note_identity"),
        UniqueConstraint("tenant_id", "environment", "idempotency_key", name="uq_credit_note_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    affected_emission_id: Mapped[str] = mapped_column(ForeignKey("fiscal_emissions.id"), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False, default="07")
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    affected_document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    affected_series: Mapped[str] = mapped_column(String(4), nullable=False)
    affected_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    mechanism: Mapped[str] = mapped_column(String(32), nullable=False, default="FULL_REVERSAL")
    catalog_version: Mapped[str] = mapped_column(String(16), nullable=False, default="09-v1")
    monetary_effect: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    taxable_effect: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    igv_effect: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    adjustment_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    transport_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    tax_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    xml_path: Mapped[str | None] = mapped_column(Text)
    xml_hash: Mapped[str | None] = mapped_column(String(64))
    pdf_path: Mapped[str | None] = mapped_column(Text)
    pdf_hash: Mapped[str | None] = mapped_column(String(64))
    cdr_path: Mapped[str | None] = mapped_column(Text)
    cdr_hash: Mapped[str | None] = mapped_column(String(64))
    cdr_code: Mapped[str | None] = mapped_column(String(10))
    response_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    @property
    def has_xml(self) -> bool:
        return bool(self.xml_path)

    @property
    def has_pdf(self) -> bool:
        return bool(self.pdf_path)

    @property
    def has_cdr(self) -> bool:
        return bool(self.cdr_path)


class FiscalDebitNote(Base):
    """Independent incremental SUNAT document (08)."""
    __tablename__ = "fiscal_debit_notes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "environment", "issuer_ruc", "series", "number", name="uq_debit_note_identity"),
        UniqueConstraint("tenant_id", "environment", "idempotency_key", name="uq_debit_note_idempotency"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    affected_emission_id: Mapped[str] = mapped_column(ForeignKey("fiscal_emissions.id"), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False, default="08")
    series: Mapped[str] = mapped_column(String(4), nullable=False); number: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(2), nullable=False); reason: Mapped[str] = mapped_column(Text, nullable=False)
    affected_document_type: Mapped[str] = mapped_column(String(2), nullable=False, default="01")
    affected_series: Mapped[str] = mapped_column(String(4), nullable=False); affected_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False); taxable: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False); mechanism: Mapped[str] = mapped_column(String(32), nullable=False)
    catalog_version: Mapped[str] = mapped_column(String(16), nullable=False, default="10-v1")
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False); payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    transport_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING"); tax_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    xml_path: Mapped[str | None] = mapped_column(Text); xml_hash: Mapped[str | None] = mapped_column(String(64))
    pdf_path: Mapped[str | None] = mapped_column(Text); pdf_hash: Mapped[str | None] = mapped_column(String(64))
    cdr_path: Mapped[str | None] = mapped_column(Text); cdr_hash: Mapped[str | None] = mapped_column(String(64)); cdr_code: Mapped[str | None] = mapped_column(String(10))
    response_json: Mapped[str | None] = mapped_column(Text); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)
    @property
    def affected_document_id(self): return self.affected_emission_id
    @property
    def has_xml(self): return bool(self.xml_path)
    @property
    def has_pdf(self): return bool(self.pdf_path)
    @property
    def has_cdr(self): return bool(self.cdr_path)


class FiscalDebitNoteItem(Base):
    __tablename__ = "fiscal_debit_note_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    debit_note_id: Mapped[str] = mapped_column(ForeignKey("fiscal_debit_notes.id"), nullable=False, index=True)
    emission_item_id: Mapped[str] = mapped_column(ForeignKey("fiscal_emission_items.id"), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False); description: Mapped[str] = mapped_column(Text, nullable=False)
    taxable: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False); igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False); tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    tax_affectation_code: Mapped[str] = mapped_column(String(2), nullable=False)


class FiscalEmissionItem(Base):
    """Immutable fiscal line snapshot of an emitted document.

    Credit-note adjustments reference these rows, never products or ERP order
    lines.  The migration backfills them deterministically from the fiscal
    emission snapshot.
    """

    __tablename__ = "fiscal_emission_items"
    __table_args__ = (
        UniqueConstraint("emission_id", "line_number", name="uq_fiscal_emission_item_line"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    emission_id: Mapped[str] = mapped_column(ForeignKey("fiscal_emissions.id"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_value: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_affectation_code: Mapped[str] = mapped_column(String(2), nullable=False, default="10")
    unit_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    sku: Mapped[str | None] = mapped_column(String(100), nullable=True)
    product_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class FiscalCreditNoteItem(Base):
    """Fiscal effect recorded against one immutable original fiscal line."""

    __tablename__ = "fiscal_credit_note_items"
    __table_args__ = (
        UniqueConstraint("credit_note_id", "emission_item_id", name="uq_credit_note_item_source"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    credit_note_id: Mapped[str] = mapped_column(ForeignKey("fiscal_credit_notes.id"), nullable=False, index=True)
    emission_item_id: Mapped[str] = mapped_column(ForeignKey("fiscal_emission_items.id"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    unit_value: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    tax_affectation_code: Mapped[str] = mapped_column(String(2), nullable=False, default="10")
    adjustment_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class FiscalSequence(Base):
    __tablename__ = "fiscal_sequences"
    __table_args__ = (
        UniqueConstraint("tenant_id", "issuer_ruc", "environment", "document_type", "series", name="uq_fiscal_sequence_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class FiscalArtifactArchive(Base):
    """Transactional outbox row for archiving one fiscal artifact in R2."""

    __tablename__ = "fiscal_artifact_archives"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "entity_type",
            "entity_id",
            "artifact_kind",
            name="uq_fiscal_artifact_archive",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    public_token: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, index=True, default=_new_public_token
    )
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_kind: Mapped[str] = mapped_column(String(4), nullable=False)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bucket: Mapped[str | None] = mapped_column(String(255), nullable=True)
    object_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    archived_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)
