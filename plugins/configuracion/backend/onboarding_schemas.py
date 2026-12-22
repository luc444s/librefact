from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

OnboardingStatus = Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]


class OnboardingRead(BaseModel):
    required: bool
    status: OnboardingStatus
    certificate_configured: bool
    secondary_user_configured: bool
    ruc: str | None = None
    sol_user: str | None = None
    secondary_user: str | None = None
    last_error_code: str | None = None
    last_error_message: str | None = None
    completed_at: datetime | None = None


class OnboardingStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ruc: str
    sol_user: str
    sol_password: SecretStr

    @field_validator("ruc")
    @classmethod
    def validate_ruc(cls, value: str) -> str:
        ruc = value.strip() if isinstance(value, str) else ""
        if len(ruc) != 11 or not ruc.isdigit():
            raise ValueError("El RUC debe tener 11 dígitos.")
        return ruc

    @field_validator("sol_user")
    @classmethod
    def validate_sol_user(cls, value: str) -> str:
        sol_user = value.strip() if isinstance(value, str) else ""
        if not sol_user:
            raise ValueError("El usuario SOL es obligatorio.")
        return sol_user

    @field_validator("sol_password", mode="before")
    @classmethod
    def validate_sol_password(cls, value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("La contraseña SOL es obligatoria.")
        return value
