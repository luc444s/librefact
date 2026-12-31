from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

BackfillState = Literal["IDLE", "RUNNING", "COMPLETED", "FAILED", "UNAVAILABLE"]


class R2ArchiveCounts(BaseModel):
    pending: int = 0
    running: int = 0
    retry_wait: int = 0
    archived: int = 0
    failed: int = 0
    cancelled: int = 0
    total: int = 0


class R2ArchiveFailure(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    artifact_kind: str
    document_type: str
    series: str
    number: int
    error_code: str | None = None
    error_message: str | None = None
    updated_at: datetime | None = None


class R2ArchiveStatus(BaseModel):
    enabled: bool
    config_error: bool = False
    public_base_url_configured: bool
    counts: R2ArchiveCounts
    failures: list[R2ArchiveFailure] = Field(default_factory=list)


class R2ConnectionCheck(BaseModel):
    ok: bool
    checked_at: datetime | None = None
    latency_ms: int | None = None
    error_code: str | None = None
    message: str | None = None


class R2BackfillStart(BaseModel):
    status: Literal["RUNNING"] = "RUNNING"


class R2BackfillSummary(BaseModel):
    scanned: int = 0
    queued: int = 0
    skipped: int = 0


class R2BackfillStatus(BaseModel):
    status: BackfillState
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: R2BackfillSummary | None = None
    error_code: str | None = None
    message: str | None = None


class R2RetryFailedResult(BaseModel):
    requeued: int


class R2PdfSyncResult(BaseModel):
    scanned: int = 0
    generated: int = 0
    queued: int = 0
    skipped: int = 0
