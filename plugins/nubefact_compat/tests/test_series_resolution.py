from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.gre.backend.models import GreSeries
from plugins.nubefact_compat.backend.models import NubefactSeriesAlias
from plugins.nubefact_compat.backend.services import orchestrator, series

TENANT = "tenant-series"
USER = "user-series"
RUC = "20123456789"


def _schema(engine) -> None:
    statements = (
        "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))",
        """CREATE TABLE users (
            id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL,
            branch_id VARCHAR(36), email VARCHAR(320) NOT NULL,
            full_name VARCHAR(255) NOT NULL, password_hash VARCHAR(255) NOT NULL,
            is_active BOOLEAN NOT NULL, is_superadmin BOOLEAN NOT NULL,
            category VARCHAR(50), last_login_at DATETIME,
            created_at DATETIME, updated_at DATETIME)""",
        """CREATE TABLE cfg_document_series (
            id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL,
            branch_id VARCHAR(36), document_type VARCHAR(20) NOT NULL,
            series VARCHAR(4) NOT NULL, initial_number INTEGER NOT NULL,
            next_number INTEGER NOT NULL, is_default BOOLEAN NOT NULL,
            is_active BOOLEAN NOT NULL, created_by VARCHAR(36) NOT NULL,
            created_at DATETIME, updated_at DATETIME)""",
        """CREATE TABLE gre_series (
            id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL,
            issuer_ruc VARCHAR(11) NOT NULL, environment VARCHAR(16) NOT NULL,
            document_type VARCHAR(2) NOT NULL, series VARCHAR(4) NOT NULL,
            next_number INTEGER NOT NULL, enabled BOOLEAN NOT NULL,
            created_at DATETIME, updated_at DATETIME)""",
        """CREATE TABLE nubefact_series_aliases (
            id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL,
            document_type VARCHAR(24) NOT NULL, legacy_series VARCHAR(255) NOT NULL,
            canonical_series VARCHAR(4) NOT NULL, is_default BOOLEAN NOT NULL,
            created_at DATETIME)""",
    )
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.execute(
            text("INSERT INTO tenants(id, slug) VALUES (:id, :slug)"),
            {"id": TENANT, "slug": "series-tenant"},
        )
        connection.execute(
            text(
                """INSERT INTO users(
                    id, tenant_id, email, full_name, password_hash,
                    is_active, is_superadmin)
                VALUES (:id, :tenant, :email, :name, :password, TRUE, FALSE)"""
            ),
            {
                "id": USER,
                "tenant": TENANT,
                "email": "series@example.test",
                "name": "Series",
                "password": "x",
            },
        )


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _schema(engine)
    factory = sessionmaker(engine, class_=Session, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        engine.dispose()


def _integration():
    return SimpleNamespace(
        id="integration-series",
        tenant_id=TENANT,
        issuer_ruc=RUC,
        environment="BETA",
    )


def _add_invoice_series(db, series_name, *, active=True, is_default=False, next_number=1):
    row = ConfigDocumentSeries(
        tenant_id=TENANT,
        branch_id=None,
        document_type="FACTURA",
        series=series_name,
        initial_number=1,
        next_number=next_number,
        is_default=is_default,
        is_active=active,
        created_by=USER,
    )
    db.add(row)
    db.flush()
    return row


def _invoice_rows(db, series_name):
    return list(
        db.scalars(
            select(ConfigDocumentSeries).where(
                ConfigDocumentSeries.tenant_id == TENANT,
                ConfigDocumentSeries.document_type == "FACTURA",
                ConfigDocumentSeries.series == series_name,
            )
        )
    )


def test_missing_explicit_series_is_created_once_without_touching_next_number(db):
    integration = _integration()

    assert series.resolve(db, integration, kind=1, external_series="F005") == "F005"
    rows = _invoice_rows(db, "F005")
    assert len(rows) == 1
    assert rows[0].is_active is True
    assert rows[0].branch_id is None
    assert rows[0].next_number == 1
    assert rows[0].created_by == USER

    assert series.resolve(db, integration, kind=1, external_series="F005") == "F005"
    assert len(_invoice_rows(db, "F005")) == 1
    assert _invoice_rows(db, "F005")[0].next_number == 1


def test_explicit_inactive_series_is_rejected(db):
    _add_invoice_series(db, "F005", active=False)
    with pytest.raises(series.SeriesConfigurationError, match="inactiva"):
        series.resolve(db, _integration(), kind=1, external_series="F005")


def test_malformed_explicit_series_is_rejected(db):
    with pytest.raises(series.SeriesConfigurationError, match="Formato"):
        series.resolve(db, _integration(), kind=1, external_series="F0001")


def test_empty_explicit_series_uses_default_or_errors(db):
    with pytest.raises(series.SeriesConfigurationError, match="por defecto"):
        series.resolve(db, _integration(), kind=1, external_series="")

    _add_invoice_series(db, "F001", is_default=True)
    assert series.resolve(db, _integration(), kind=1, external_series="") == "F001"


def test_alias_returns_canonical_and_rejects_inactive_target(db):
    _add_invoice_series(db, "F002")
    db.add(
        NubefactSeriesAlias(
            integration_id=_integration().id,
            document_type="FACTURA",
            legacy_series="LEGACY",
            canonical_series="F002",
        )
    )
    db.flush()
    assert series.resolve(db, _integration(), kind=1, external_series="LEGACY") == "F002"

    row = _invoice_rows(db, "F002")[0]
    row.is_active = False
    db.flush()
    with pytest.raises(series.SeriesConfigurationError, match="canónica"):
        series.resolve(db, _integration(), kind=1, external_series="LEGACY")


def test_gre_explicit_series_is_created_with_issuer_and_environment(db):
    integration = _integration()
    assert series.resolve(db, integration, kind=7, external_series="T005") == "T005"
    row = db.scalar(
        select(GreSeries).where(
            GreSeries.tenant_id == TENANT,
            GreSeries.series == "T005",
        )
    )
    assert row is not None
    assert row.issuer_ruc == RUC
    assert row.environment == "BETA"
    assert row.document_type == "09"
    assert row.enabled is True

    assert series.resolve(db, integration, kind=7, external_series="T005") == "T005"
    count = db.scalar(
        text("SELECT count(*) FROM gre_series WHERE series = 'T005'")
    )
    assert int(count) == 1


def test_gre_series_format_is_type_specific(db):
    with pytest.raises(series.SeriesConfigurationError, match="Formato"):
        series.resolve(db, _integration(), kind=7, external_series="V005")
    with pytest.raises(series.SeriesConfigurationError, match="Formato"):
        series.resolve(db, _integration(), kind=8, external_series="T005")


def test_note_series_is_created_for_its_document_type(db):
    assert series.resolve(db, _integration(), kind=3, external_series="F009") == "F009"
    row = db.scalar(
        select(ConfigDocumentSeries).where(
            ConfigDocumentSeries.tenant_id == TENANT,
            ConfigDocumentSeries.document_type == "NOTA_CREDITO",
            ConfigDocumentSeries.series == "F009",
        )
    )
    assert row is not None
    assert row.created_by == USER


def test_invoice_emission_advances_series_correlative_monotonically(monkeypatch):
    from plugins.nubefact_compat.backend.services import order_bridge
    from plugins.nubefact_compat.backend.services.contract import normalize

    data = normalize(
        {
            "operacion": "generar_comprobante",
            "tipo_de_comprobante": "1",
            "serie": "F005",
            "numero": "123",
            "fecha_de_emision": "04-11-2026",
            "cliente_tipo_de_documento": "6",
            "cliente_numero_de_documento": "20100070970",
            "cliente_denominacion": "CLIENTE",
            "items": [
                {
                    "unidad_de_medida": "NIU",
                    "descripcion": "PRODUCTO",
                    "cantidad": "1",
                    "valor_unitario": "100",
                    "igv": "18",
                    "total": "118",
                }
            ],
        }
    )
    row = SimpleNamespace(id="series-id", next_number=1)
    captured = []

    class FakeDb:
        def add(self, value):
            captured.append(value)

        def flush(self):
            return None

    monkeypatch.setattr(order_bridge, "find_order_by_identity", lambda *a, **k: None)
    monkeypatch.setattr(order_bridge, "_series", lambda *a, **k: row)
    monkeypatch.setattr(order_bridge, "_first_user", lambda *a: SimpleNamespace(id=USER))

    order = order_bridge.create_order_from_nubefact(FakeDb(), _integration(), data)

    assert order.document_series == "F005"
    assert order.document_number == 123
    assert row.next_number >= 124
    assert captured == [order]


def test_canonical_collision_raises_without_renumbering(monkeypatch):
    data = {"tipo_de_comprobante": 1, "serie": "F005", "numero": 123}
    monkeypatch.setattr(orchestrator, "_canonical_identity_taken", lambda *args: True)

    with pytest.raises(orchestrator.CompatibilityConflict):
        orchestrator._ensure_canonical_available(object(), object(), data)

    assert data["numero"] == 123


def test_concurrent_series_creation_produces_single_row(pg_factory):
    with pg_factory() as setup:
        setup.execute(
            text(
                """CREATE TABLE IF NOT EXISTS users (
                    id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL,
                    branch_id VARCHAR(36), email VARCHAR(320) NOT NULL,
                    full_name VARCHAR(255) NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    is_active BOOLEAN NOT NULL, is_superadmin BOOLEAN NOT NULL,
                    category VARCHAR(50), last_login_at TIMESTAMPTZ,
                    created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ)"""
            )
        )
        setup.execute(
            text(
                """CREATE TABLE IF NOT EXISTS cfg_document_series (
                    id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL,
                    branch_id VARCHAR(36), document_type VARCHAR(20) NOT NULL,
                    series VARCHAR(4) NOT NULL, initial_number INTEGER NOT NULL,
                    next_number INTEGER NOT NULL, is_default BOOLEAN NOT NULL,
                    is_active BOOLEAN NOT NULL, created_by VARCHAR(36) NOT NULL,
                    created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ)"""
            )
        )
        setup.execute(
            text("INSERT INTO tenants(id, slug) VALUES (:id, :slug)"),
            {"id": TENANT, "slug": "concurrent-series"},
        )
        setup.execute(
            text(
                """INSERT INTO users(
                    id, tenant_id, email, full_name, password_hash,
                    is_active, is_superadmin)
                VALUES (:id, :tenant, :email, :name, :password, TRUE, FALSE)"""
            ),
            {
                "id": USER,
                "tenant": TENANT,
                "email": "concurrent@example.test",
                "name": "Concurrent",
                "password": "x",
            },
        )
        setup.commit()

    from concurrent.futures import ThreadPoolExecutor

    def create(_: int) -> str:
        with pg_factory() as session:
            resolved = series.resolve(
                session, _integration(), kind=1, external_series="F009"
            )
            session.commit()
            return resolved

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(create, range(4)))

    assert results == ["F009"] * 4
    with pg_factory() as check:
        count = check.execute(
            text(
                "SELECT count(*) FROM cfg_document_series "
                "WHERE tenant_id = :tenant AND document_type = 'FACTURA' AND series = 'F009'"
            ),
            {"tenant": TENANT},
        ).scalar()
    assert int(count) == 1
