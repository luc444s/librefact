from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.gre.backend.errors import GreConflict
from plugins.gre.backend.models import GreSeries
from plugins.gre.backend.services import preflight

SERIES_PATTERN = re.compile(r"^[TV][0-9]{3}$")


def validate_series(document_type: str, series: str) -> None:
    if document_type not in ("09", "31"):
        raise ValueError("El tipo de guía debe ser 09 o 31")
    if SERIES_PATTERN.match(series) is None:
        raise ValueError("La serie GRE debe tener el formato T### o V###")
    if document_type == "09" and not series.startswith("T"):
        raise ValueError("El tipo 09 requiere una serie T###")
    if document_type == "31" and not series.startswith("V"):
        raise ValueError("El tipo 31 requiere una serie V###")


def create_series(
    db: Session,
    *,
    tenant_id: str,
    environment_value: str,
    document_type: str,
    series: str,
    next_number: int | None = None,
    enabled: bool = True,
) -> GreSeries:
    validate_series(document_type, series)
    if next_number is not None and next_number < 1:
        raise ValueError("El siguiente correlativo GRE debe ser mayor que cero")
    env = preflight.environment(environment_value)
    ruc = preflight.tenant_ruc(db, tenant_id)

    existing = db.scalar(
        select(GreSeries).where(
            GreSeries.tenant_id == tenant_id,
            GreSeries.issuer_ruc == ruc,
            GreSeries.environment == env,
            GreSeries.document_type == document_type,
            GreSeries.series == series,
        )
    )
    if existing is not None:
        if next_number is not None and next_number < existing.next_number:
            raise GreConflict(
                "No se puede retroceder el correlativo de una serie GRE ya reservada.",
                code="SERIES_REWIND_FORBIDDEN",
            )
        if next_number is not None and next_number > existing.next_number:
            existing.next_number = next_number
        existing.enabled = enabled
        db.flush()
        return existing

    record = GreSeries(
        tenant_id=tenant_id,
        issuer_ruc=ruc,
        environment=env,
        document_type=document_type,
        series=series,
        next_number=next_number or 1,
        enabled=enabled,
    )
    db.add(record)
    db.flush()
    return record


def list_series(
    db: Session,
    *,
    tenant_id: str,
    environment_value: str | None = None,
) -> list[GreSeries]:
    statement = select(GreSeries).where(GreSeries.tenant_id == tenant_id)
    if environment_value:
        statement = statement.where(GreSeries.environment == preflight.environment(environment_value))
    statement = statement.order_by(GreSeries.created_at.desc())
    return list(db.scalars(statement))
