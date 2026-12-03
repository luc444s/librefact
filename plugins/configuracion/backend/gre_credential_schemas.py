from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


GreEnvironment = Literal["BETA", "PRODUCTION"]


class GreCredentialWrite(BaseModel):
    client_id: str = Field(min_length=1, max_length=512)
    client_secret: str = Field(min_length=1, max_length=4096)

    @field_validator("client_id", "client_secret")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Las credenciales GRE son obligatorias.")
        return value


class GreCredentialMetadata(BaseModel):
    environment: GreEnvironment
    ruc: str
    configured: bool
    updated_at: datetime | None


class GrePreflight(BaseModel):
    status: Literal["READY", "NOT_READY"]
    code: str


class GreCredentialVerification(BaseModel):
    status: Literal["READY", "NOT_READY"]
    code: str
    environment: str
    ruc: str
    expires_at: datetime | None = None
