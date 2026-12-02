from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CertificateMetadataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ruc: str
    subject: str
    issuer: str
    serial: str
    not_before: datetime
    not_after: datetime
    fingerprint_sha256: str
    filename: str
    sol_user: str
    uploaded_at: datetime
