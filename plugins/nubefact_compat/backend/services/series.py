"""Resolve caller-facing series to configured four-character fiscal series.

The caller's explicit series is authoritative: it is used verbatim when it is a
valid, active series, auto-created when it is valid but missing, and rejected
when it is malformed or inactive.  A series is never silently replaced by the
tenant default.
"""

from __future__ import annotations

import re

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from systutor.kernel.auth.models import User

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

GRE_DOCUMENT_TYPES = ("09", "31")

_SERIES_PATTERNS = {
    "FACTURA": re.compile(r"^F[0-9]{3}$"),
    "BOLETA": re.compile(r"^B[0-9]{3}$"),
    "NOTA_CREDITO": re.compile(r"^[FB][0-9]{3}$"),
    "NOTA_DEBITO": re.compile(r"^[FB][0-9]{3}$"),
    "09": re.compile(r"^T[0-9]{3}$"),
    "31": re.compile(r"^V[0-9]{3}$"),
}


class SeriesConfigurationError(ValueError):
    pass


def document_type(kind: int) -> str:
    try:
        return DOCUMENT_TYPES[int(kind)]
    except (KeyError, TypeError, ValueError) as exc:
        raise SeriesConfigurationError("Tipo de comprobante sin configuración de serie") from exc


def series_format(document_type: str) -> str:
    """Return the human-readable rule for a document type's series."""
    return {
        "FACTURA": "F seguido de tres dígitos",
        "BOLETA": "B seguido de tres dígitos",
        "NOTA_CREDITO": "F o B seguido de tres dígitos",
        "NOTA_DEBITO": "F o B seguido de tres dígitos",
        "09": "T seguido de tres dígitos",
        "31": "V seguido de tres dígitos",
    }[document_type]


def _is_gre(document_type: str) -> bool:
    return document_type in GRE_DOCUMENT_TYPES


def _series_column(store):
    return store.enabled if hasattr(store, "enabled") else store.is_active


def _lookup(db: Session, integration, *, document_type: str, series: str):
    """Return the stored series row (active or not) for the given identity."""
    if _is_gre(document_type):
        from plugins.gre.backend.models import GreSeries

        return db.scalar(
            select(GreSeries).where(
                GreSeries.tenant_id == integration.tenant_id,
                GreSeries.issuer_ruc == integration.issuer_ruc,
                GreSeries.environment == str(integration.environment).upper(),
                GreSeries.document_type == document_type,
                GreSeries.series == series,
            )
        )
    return db.scalar(
        select(ConfigDocumentSeries)
        .where(
            ConfigDocumentSeries.tenant_id == integration.tenant_id,
            ConfigDocumentSeries.document_type == document_type,
            ConfigDocumentSeries.series == series,
        )
        .order_by(ConfigDocumentSeries.branch_id.asc().nullsfirst())
    )


def _configured(db: Session, integration, *, document_type: str, series: str):
    row = _lookup(db, integration, document_type=document_type, series=series)
    if row is None or not _series_column(row):
        return None
    return row


def _default(db: Session, integration, *, document_type: str):
    if _is_gre(document_type):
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


def _tenant_user(db: Session, tenant_id: str) -> User | None:
    statement = select(User).where(User.tenant_id == tenant_id)
    active = db.scalar(
        statement.where(User.is_active.is_(True)).order_by(User.created_at, User.id)
    )
    if active is not None:
        return active
    return db.scalar(statement.order_by(User.created_at, User.id))


def _advisory_lock(db: Session, key: str) -> None:
    """Serialize canonical-series creation on PostgreSQL.

    The in-database unique index remains the final arbiter on every dialect;
    the advisory lock only closes the read-then-insert race window.
    """
    bind = db.get_bind() if db is not None else None
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})


def _lock_key(integration, *, document_type: str, series: str) -> str:
    parts = [str(integration.tenant_id), document_type, series]
    if _is_gre(document_type):
        parts = [
            str(integration.tenant_id),
            str(integration.issuer_ruc),
            str(integration.environment).upper(),
            document_type,
            series,
        ]
    return "series:" + ":".join(parts)


def _create(db: Session, integration, *, document_type: str, series: str):
    """Idempotently create a missing series for the integration's identity."""
    _advisory_lock(db, _lock_key(integration, document_type=document_type, series=series))
    existing = _lookup(db, integration, document_type=document_type, series=series)
    if existing is not None:
        if not _series_column(existing):
            raise SeriesConfigurationError(
                f"La serie {series} está inactiva para {document_type}"
            )
        return existing

    if _is_gre(document_type):
        from plugins.gre.backend.models import GreSeries

        row = GreSeries(
            tenant_id=integration.tenant_id,
            issuer_ruc=integration.issuer_ruc,
            environment=str(integration.environment).upper(),
            document_type=document_type,
            series=series,
            next_number=1,
            enabled=True,
        )
    else:
        created_by = _tenant_user(db, integration.tenant_id)
        if created_by is None:
            raise SeriesConfigurationError(
                "No hay usuario del tenant para crear la serie solicitada"
            )
        row = ConfigDocumentSeries(
            tenant_id=integration.tenant_id,
            branch_id=None,
            document_type=document_type,
            series=series,
            initial_number=1,
            next_number=1,
            is_default=False,
            is_active=True,
            created_by=created_by.id,
        )

    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        # Another writer won the race; reuse its row instead of duplicating it.
        existing = _lookup(db, integration, document_type=document_type, series=series)
        if existing is None:
            raise
        if not _series_column(existing):
            raise SeriesConfigurationError(
                f"La serie {series} está inactiva para {document_type}"
            )
        return existing
    return row


def resolve(db: Session, integration, *, kind: int, external_series: str) -> str:
    raw = str(external_series or "")
    dtype = document_type(kind)

    if not raw.strip():
        row = _default(db, integration, document_type=dtype)
        if row is None:
            raise SeriesConfigurationError(
                f"No hay serie canónica activa por defecto para {dtype}; configure un alias o una serie default"
            )
        return row.series

    alias = db.scalar(
        select(NubefactSeriesAlias).where(
            NubefactSeriesAlias.integration_id == integration.id,
            NubefactSeriesAlias.document_type == dtype,
            NubefactSeriesAlias.legacy_series == raw,
        )
    )
    if alias is not None:
        row = _configured(
            db, integration, document_type=dtype, series=alias.canonical_series
        )
        if row is None:
            raise SeriesConfigurationError(
                f"El alias de serie {raw!r} apunta a una serie canónica inactiva o inexistente"
            )
        return alias.canonical_series

    candidate = raw.strip().upper()
    pattern = _SERIES_PATTERNS.get(dtype)
    if pattern is None or pattern.match(candidate) is None:
        raise SeriesConfigurationError(
            f"Formato de serie {raw!r} no válido para {dtype}; se espera {series_format(dtype)}"
        )

    row = _lookup(db, integration, document_type=dtype, series=candidate)
    if row is not None:
        if not _series_column(row):
            raise SeriesConfigurationError(
                f"La serie {candidate} está inactiva para {dtype}"
            )
        return candidate

    _create(db, integration, document_type=dtype, series=candidate)
    return candidate
