from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Reissue3111Request(BaseModel):
    dry_run: bool = False
    emission_id: str | None = None
    limit: int = 5
    confirm_reuse_correlative: bool = False


class Reissue3111Item(BaseModel):
    model_config = ConfigDict(extra="allow")

    emission_id: str | None = None
    status: str | None = None
    reissued: bool = False
    reason: str | None = None
    eligible: bool | None = None
    ready: bool | None = None
    blocked: bool | None = None
    reasons: list[str] = Field(default_factory=list)


class Reissue3111Response(BaseModel):
    dry_run: bool
    processed: int
    results: list[Reissue3111Item] = Field(default_factory=list)
    candidates: list[Reissue3111Item] = Field(default_factory=list)
