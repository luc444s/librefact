from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from systutor.core.database import Base

JOB_STATUSES = (
    "PENDING",
    "RUNNING",
    "RETRY_WAIT",
    "COMPLETED",
    "CANCELLED",
    "DEAD",
    "MANUAL_REVIEW",
)
ACTIVE_JOB_STATUSES = ("PENDING", "RUNNING", "RETRY_WAIT")
FINAL_JOB_STATUSES = ("COMPLETED", "CANCELLED", "DEAD", "MANUAL_REVIEW")
JOB_TYPES = (
    "GRE_TICKET_STATUS",
    "CREDIT_NOTE_RECONCILIATION",
    "DEBIT_NOTE_RECONCILIATION",
    "INVOICE_RECONCILIATION",
    "RECEIPT_RECONCILIATION",
    "ANNULMENT_TICKET_STATUS",
    "EXTERNAL_DOCUMENT_RECONCILIATION",
)
ENTITY_TYPES = ("GRE_DOCUMENT", "CREDIT_NOTE", "DEBIT_NOTE", "FISCAL_EMISSION", "FISCAL_ANNULMENT", "NUBEFACT_REQUEST")
DEFAULT_MAX_ATTEMPTS = 8
GRE_PRIORITY = 100
NOTE_PRIORITY = 10


def new_uuid() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class FiscalJob(Base):
    """Durable fiscal job coordinated with PostgreSQL leases.

    Only one active job may exist for the same tenant, type and entity. The
    partial unique index is the database-level enforcement of that rule.
    """

    __tablename__ = "fiscal_jobs"
    __table_args__ = (
        Index("ix_fiscal_jobs_tenant", "tenant_id"),
        Index("ix_fiscal_jobs_entity", "entity_type", "entity_id"),
        Index(
            "ix_fiscal_jobs_claim",
            "status",
            "available_at",
            "priority",
            "created_at",
        ),
        Index("ix_fiscal_jobs_lease", "locked_until"),
        Index(
            "uq_fiscal_jobs_active",
            "tenant_id",
            "job_type",
            "entity_type",
            "entity_id",
            unique=True,
            postgresql_where=text(
                "status IN ('PENDING', 'RUNNING', 'RETRY_WAIT')"
            ),
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'RETRY_WAIT', 'COMPLETED', "
            "'CANCELLED', 'DEAD', 'MANUAL_REVIEW')",
            name="ck_fiscal_jobs_status",
        ),
        CheckConstraint(
            "job_type IN ('GRE_TICKET_STATUS', 'CREDIT_NOTE_RECONCILIATION', "
            "'DEBIT_NOTE_RECONCILIATION', 'INVOICE_RECONCILIATION', "
            "'RECEIPT_RECONCILIATION', 'ANNULMENT_TICKET_STATUS', "
            "'EXTERNAL_DOCUMENT_RECONCILIATION')",
            name="ck_fiscal_jobs_type",
        ),
        CheckConstraint(
            "entity_type IN ('GRE_DOCUMENT', 'CREDIT_NOTE', 'DEBIT_NOTE', "
            "'FISCAL_EMISSION', 'FISCAL_ANNULMENT', 'NUBEFACT_REQUEST')",
            name="ck_fiscal_jobs_entity_type",
        ),
        CheckConstraint(
            "environment IN ('BETA', 'PRODUCTION')",
            name="ck_fiscal_jobs_environment",
        ),
        CheckConstraint(
            "length(issuer_ruc) = 11 AND "
            "issuer_ruc >= '00000000000' AND issuer_ruc <= '99999999999'",
            name="ck_fiscal_jobs_issuer_ruc",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_fiscal_jobs_attempts"),
        CheckConstraint("max_attempts >= 1", name="ck_fiscal_jobs_max_attempts"),
        CheckConstraint("payload_version >= 1", name="ck_fiscal_jobs_payload_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), nullable=False
    )
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    issuer_ruc: Mapped[str] = mapped_column(String(11), nullable=False)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    deduplication_key: Mapped[str] = mapped_column(String(255), nullable=False)
    payload_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=NOTE_PRIORITY)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=DEFAULT_MAX_ATTEMPTS
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_log_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class FiscalJobAttempt(Base):
    """Sanitized technical history of one lease execution."""

    __tablename__ = "fiscal_job_attempts"
    __table_args__ = (
        Index("ix_fiscal_job_attempts_job", "job_id", "started_at"),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('completed', 'retry', "
            "'manual_review', 'cancelled', 'lease_expired', 'released')",
            name="ck_fiscal_job_attempts_outcome",
        ),
        CheckConstraint("attempt_number >= 1", name="ck_fiscal_job_attempts_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("fiscal_jobs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    instance_id: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    correlation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class FiscalJobAction(Base):
    """Immutable audit record for a tenant-scoped human operation."""

    __tablename__ = "fiscal_job_actions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str] = mapped_column(ForeignKey("fiscal_jobs.id"), nullable=False)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    previous_status: Mapped[str] = mapped_column(String(16), nullable=False)
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class FiscalJobArchive(Base):
    """Sanitized, immutable retention summary."""

    __tablename__ = "fiscal_job_archives"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_job_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    final_status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
