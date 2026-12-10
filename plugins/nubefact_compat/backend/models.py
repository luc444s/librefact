from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from systutor.core.database import Base


def _uuid() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class NubefactIntegration(Base):
    __tablename__ = "nubefact_integrations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, unique=True, index=True)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False, default="BETA")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    compat_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="legacy_permissive")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NubefactToken(Base):
    __tablename__ = "nubefact_tokens"
    __table_args__ = (UniqueConstraint("integration_id", "selector", name="uq_nubefact_token_selector"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    integration_id: Mapped[str] = mapped_column(ForeignKey("nubefact_integrations.id"), nullable=False, index=True)
    selector: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NubefactRateWindow(Base):
    __tablename__ = "nubefact_rate_windows"
    __table_args__ = (UniqueConstraint("integration_id", "window_start", name="uq_nubefact_rate_window"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    integration_id: Mapped[str] = mapped_column(ForeignKey("nubefact_integrations.id"), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class NubefactAudit(Base):
    __tablename__ = "nubefact_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    integration_id: Mapped[str] = mapped_column(ForeignKey("nubefact_integrations.id"), nullable=False, index=True)
    token_id: Mapped[str | None] = mapped_column(ForeignKey("nubefact_tokens.id"))
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NubefactSeriesAlias(Base):
    __tablename__ = "nubefact_series_aliases"
    __table_args__ = (
        UniqueConstraint(
            "integration_id", "document_type", "legacy_series",
            name="uq_nubefact_series_alias_identity",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    integration_id: Mapped[str] = mapped_column(ForeignKey("nubefact_integrations.id"), nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    legacy_series: Mapped[str] = mapped_column(String(255), nullable=False)
    canonical_series: Mapped[str] = mapped_column(String(4), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NubefactExternalIdentity(Base):
    """Stable bridge from the caller identity to the canonical fiscal identity."""

    __tablename__ = "nubefact_external_identities"
    __table_args__ = (
        UniqueConstraint(
            "integration_id", "environment", "document_type", "external_series", "external_number",
            name="uq_nubefact_external_identity",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    integration_id: Mapped[str] = mapped_column(ForeignKey("nubefact_integrations.id"), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    document_type: Mapped[str] = mapped_column(String(8), nullable=False)
    external_series: Mapped[str] = mapped_column(String(255), nullable=False)
    external_number: Mapped[int] = mapped_column(Integer, nullable=False)
    canonical_series: Mapped[str] = mapped_column(String(4), nullable=False)
    canonical_number: Mapped[int] = mapped_column(Integer, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
