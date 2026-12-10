"""Resolve caller-facing series to configured four-character fiscal series."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.nubefact_compat.backend.models import NubefactSeriesAlias


DOCUMENT_TYPES = {
    1: "FACTURA",
    2: "BOLETA",
    3: "NOTA_CREDITO",
    4: "NOTA_DEBITO",
    7: "09",
    8: "31",
}


class SeriesConfigurationError(ValueError):
    pass


def document_type(kind: int) -> str:
    try:
        return DOCUMENT_TYPES[int(kind)]
    except (KeyError, TypeError, ValueError) as exc:
        raise SeriesConfigurationError("Tipo de comprobante sin configuración de serie") from exc


def _configured(db: Session, integration, *, document_type: str, series: str):
    if document_type in ("09", "31"):
        from plugins.gre.backend.models import GreSeries

        return db.scalar(
            select(GreSeries).where(
                GreSeries.tenant_id == integration.tenant_id,
                GreSeries.issuer_ruc == integration.issuer_ruc,
                GreSeries.environment == str(integration.environment).upper(),
                GreSeries.document_type == document_type,
                GreSeries.series == series,
                GreSeries.enabled.is_(True),
            )
        )
    return db.scalar(
        select(ConfigDocumentSeries).where(
            ConfigDocumentSeries.tenant_id == integration.tenant_id,
            ConfigDocumentSeries.document_type == document_type,
            ConfigDocumentSeries.series == series,
            ConfigDocumentSeries.is_active.is_(True),
        )
    )


def _default(db: Session, integration, *, document_type: str):
    if document_type in ("09", "31"):
        from plugins.gre.backend.models import GreSeries

        return db.scalar(
            select(GreSeries).where(
                GreSeries.tenant_id == integration.tenant_id,
                GreSeries.issuer_ruc == integration.issuer_ruc,
                GreSeries.environment == str(integration.environment).upper(),
                GreSeries.document_type == document_type,
                GreSeries.enabled.is_(True),
            ).order_by(GreSeries.created_at, GreSeries.series)
        )
    return db.scalar(
        select(ConfigDocumentSeries).where(
            ConfigDocumentSeries.tenant_id == integration.tenant_id,
            ConfigDocumentSeries.document_type == document_type,
            ConfigDocumentSeries.is_default.is_(True),
            ConfigDocumentSeries.is_active.is_(True),
        ).order_by(ConfigDocumentSeries.branch_id.asc().nullsfirst(), ConfigDocumentSeries.series)
    )


def resolve(db: Session, integration, *, kind: int, external_series: str) -> str:
    raw = str(external_series)
    if not raw.strip():
        raise SeriesConfigurationError("La serie externa no puede estar vacía")
    dtype = document_type(kind)
    alias = db.scalar(
        select(NubefactSeriesAlias).where(
            NubefactSeriesAlias.integration_id == integration.id,
            NubefactSeriesAlias.document_type == dtype,
            NubefactSeriesAlias.legacy_series == raw,
        )
    )
    if alias is not None:
        row = _configured(db, integration, document_type=dtype, series=alias.canonical_series)
        if row is None:
            raise SeriesConfigurationError(
                f"El alias de serie {raw!r} apunta a una serie canónica inactiva o inexistente"
            )
        return alias.canonical_series
    candidate = raw.upper()
    if len(candidate) == 4 and _configured(db, integration, document_type=dtype, series=candidate):
        return candidate
    row = _default(db, integration, document_type=dtype)
    if row is None:
        raise SeriesConfigurationError(
            f"No hay serie canónica activa por defecto para {dtype}; configure un alias o una serie default"
        )
    return row.series
