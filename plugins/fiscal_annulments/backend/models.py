from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from systutor.core.database import Base


def _uuid() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class FiscalAnnulment(Base):
    __tablename__ = "fiscal_annulments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "environment", "idempotency_key", name="uq_fiscal_annulment_idempotency"),
        UniqueConstraint("tenant_id", "issuer_ruc", "environment", "communication_type", "generation_date", "sequence", name="uq_fiscal_annulment_identity"),
        CheckConstraint("communication_type IN ('RA','RC')", name="ck_fiscal_annulment_type"),
        CheckConstraint("transport_status IN ('PENDING','PREPARED','SENDING','SENT','TIMEOUT','ERROR')", name="ck_fiscal_annulment_transport"),
        CheckConstraint("tax_status IN ('PENDING','ACCEPTED','ACCEPTED_WITH_OBSERVATIONS','REJECTED','UNKNOWN')", name="ck_fiscal_annulment_tax"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    original_document_id: Mapped[str | None] = mapped_column(ForeignKey("fiscal_emissions.id"), nullable=True, index=True)
    external_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="PE_SUNAT_GREENTER")
    communication_type: Mapped[str] = mapped_column(String(2), nullable=False)
    generation_date: Mapped[date] = mapped_column(Date, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    identifier: Mapped[str] = mapped_column(String(32), nullable=False)
    original_document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    original_series: Mapped[str] = mapped_column(String(4), nullable=False)
    original_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    original_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    original_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(8), nullable=False, default="01")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    normative_version: Mapped[str] = mapped_column(String(32), nullable=False, default="SUNAT-RA-RC-2024-v1")
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False, default=_uuid)
    transport_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    tax_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    signed_xml_base64: Mapped[str | None] = mapped_column(Text)
    xml_hash: Mapped[str | None] = mapped_column(String(64))
    ticket: Mapped[str | None] = mapped_column(String(128))
    cdr_zip_base64: Mapped[str | None] = mapped_column(Text)
    cdr_hash: Mapped[str | None] = mapped_column(String(64))
    cdr_code: Mapped[str | None] = mapped_column(String(10))
    cdr_description: Mapped[str | None] = mapped_column(Text)
    cdr_observations_json: Mapped[str | None] = mapped_column(Text)
    response_json: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    @property
    def has_xml(self) -> bool:
        return bool(self.signed_xml_base64)

    @property
    def has_cdr(self) -> bool:
        return bool(self.cdr_zip_base64)
