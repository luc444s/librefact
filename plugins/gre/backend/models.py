from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from systutor.core.database import Base


def new_uuid() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class GreSeries(Base):
    __tablename__ = "gre_series"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "issuer_ruc",
            "environment",
            "document_type",
            "series",
            name="uq_gre_series_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class GreDocument(Base):
    """Independent, immutable fiscal GRE document.

    A row is reserved exactly once and never re-numbered. Transport and tax
    status are intentionally separate so a timeout is not a rejection.
    """

    __tablename__ = "gre_documents"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "environment",
            "issuer_ruc",
            "document_type",
            "series",
            "number",
            name="uq_gre_document_identity",
        ),
        UniqueConstraint(
            "tenant_id",
            "environment",
            "idempotency_key",
            name="uq_gre_document_idempotency",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    document_type: Mapped[str] = mapped_column(String(2), nullable=False, default="09")
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    doc_status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    transport_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    tax_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ticket: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    xml_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    xml_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    zip_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    zip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cdr_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cdr_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cdr_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cdr_observations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    @property
    def has_xml(self) -> bool:
        return bool(self.xml_path)

    @property
    def has_zip(self) -> bool:
        return bool(self.zip_path)

    @property
    def has_cdr(self) -> bool:
        return bool(self.cdr_path)
