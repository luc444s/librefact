from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.fiscal_annulments.backend.models import FiscalAnnulment
from plugins.fiscal_queue.backend.models import FiscalJob
from plugins.nubefact_compat.backend.models import (
    NubefactExternalIdentity,
    NubefactIntegration,
)
from plugins.ventas.facturacion.backend.models import (
    FiscalCreditNote,
    FiscalCreditNoteItem,
    FiscalDebitNote,
    FiscalDebitNoteItem,
    FiscalEmission,
    FiscalEmissionItem,
)
from plugins.ventas.facturacion.backend.services import emission_purge

TENANT = "tenant-1"
OTHER_TENANT = "tenant-2"


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))"))
        connection.execute(text("INSERT INTO tenants (id, slug) VALUES (:id, 'tenant-1')"), {"id": TENANT})
        connection.execute(text("INSERT INTO tenants (id, slug) VALUES (:id, 'tenant-2')"), {"id": OTHER_TENANT})
        connection.execute(text("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO users (id) VALUES ('user-1')"))
        connection.execute(text("CREATE TABLE crm_customers (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE cfg_document_series (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text(
            "CREATE TABLE ventas_orders (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL, "
            "document_type VARCHAR(20), status VARCHAR(20), order_date DATE, created_by VARCHAR(36), "
            "document_series VARCHAR(4), document_number INTEGER, document_full_number VARCHAR(20))"
        ))
        connection.execute(text(
            "CREATE TABLE ventas_order_items (id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL, "
            "description VARCHAR(255))"
        ))
        connection.execute(text(
            "CREATE TABLE ventas_order_events (id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL, "
            "to_status VARCHAR(20))"
        ))
        for model in (
            FiscalEmission,
            FiscalEmissionItem,
            FiscalCreditNote,
            FiscalCreditNoteItem,
            FiscalDebitNote,
            FiscalDebitNoteItem,
            FiscalAnnulment,
            FiscalJob,
            NubefactIntegration,
            NubefactExternalIdentity,
        ):
            model.__table__.create(connection)
    with Session(engine) as session:
        yield session


def _emission(db: Session, *, environment: str = "BETA", number: int = 1269, tenant_id: str = TENANT) -> FiscalEmission:
    emission = FiscalEmission(
        tenant_id=tenant_id,
        order_id="order-1",
        document_type="FACTURA",
        document_series="F001",
        document_number=number,
        status="ACCEPTED",
        environment=environment,
        attempt_count=1,
    )
    db.add(emission)
    db.commit()
    return emission


def _item(db: Session, emission: FiscalEmission) -> FiscalEmissionItem:
    item = FiscalEmissionItem(
        tenant_id=emission.tenant_id,
        emission_id=emission.id,
        line_number=1,
        description="ITEM",
        quantity=1,
        unit_value=66.1017,
        discount=0,
        subtotal=66.1017,
        igv=11.8983,
        tax_rate=18,
        total=78,
        tax_affectation_code="10",
        snapshot_json="{}",
    )
    db.add(item)
    db.commit()
    return item


def _job(db: Session, emission: FiscalEmission) -> FiscalJob:
    job = FiscalJob(
        tenant_id=emission.tenant_id,
        environment=emission.environment,
        issuer_ruc="20123456789",
        job_type="INVOICE_RECONCILIATION",
        entity_type="FISCAL_EMISSION",
        entity_id=emission.id,
        deduplication_key=f"emission:{emission.id}",
        payload_json={},
    )
    db.add(job)
    db.commit()
    return job


def _external_identity(db: Session, emission: FiscalEmission) -> NubefactExternalIdentity:
    integration = NubefactIntegration(
        tenant_id=emission.tenant_id,
        issuer_ruc="20123456789",
        environment=emission.environment,
    )
    db.add(integration)
    db.flush()
    identity = NubefactExternalIdentity(
        integration_id=integration.id,
        environment=emission.environment,
        document_type="1",
        external_series="F001",
        external_number=emission.document_number,
        canonical_series=emission.document_series,
        canonical_number=emission.document_number,
        payload_hash="hash",
    )
    db.add(identity)
    db.commit()
    return identity


def test_purge_beta_emission_removes_all_local_traces_and_frees_correlative(
    db: Session, tmp_path, monkeypatch
):
    monkeypatch.setattr(emission_purge, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(emission_purge, "_STORAGE_ROOT", tmp_path / "storage" / "sunat")
    db.execute(text(
        "INSERT INTO ventas_orders (id, tenant_id, document_type, status, order_date, created_by) "
        "VALUES ('order-1', :tenant, 'FACTURA', 'CONFIRMED', '2026-12-10', 'user-1')"
    ), {"tenant": TENANT})
    db.execute(text(
        "INSERT INTO ventas_order_items (id, order_id, description) "
        "VALUES ('order-item-1', 'order-1', 'ITEM')"
    ))
    db.execute(text(
        "INSERT INTO ventas_order_events (id, order_id, to_status) "
        "VALUES ('order-event-1', 'order-1', 'CONFIRMED')"
    ))
    db.commit()
    emission = _emission(db)
    item = _item(db, emission)
    job = _job(db, emission)
    identity = _external_identity(db, emission)
    xml_path = tmp_path / "storage" / "sunat" / "xml" / "F001-1269.xml"
    cdr_path = tmp_path / "storage" / "sunat" / "cdr" / "F001-1269.zip"
    for path in (xml_path, cdr_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"artifact")
    emission.xml_path = str(xml_path.relative_to(tmp_path))
    emission.cdr_zip_path = str(cdr_path.relative_to(tmp_path))
    db.commit()
    emission_id, item_id, job_id, identity_id = emission.id, item.id, job.id, identity.id

    summary = emission_purge.purge_beta_emission(
        db, tenant_id=TENANT, emission_id=emission_id
    )

    assert summary["document_series"] == "F001"
    assert summary["document_number"] == 1269
    assert db.execute(text("SELECT count(*) FROM fiscal_emissions WHERE id = :id"), {"id": emission_id}).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM fiscal_emission_items WHERE id = :id"), {"id": item_id}).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM fiscal_jobs WHERE id = :id"), {"id": job_id}).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM nubefact_external_identities WHERE id = :id"), {"id": identity_id}).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM ventas_orders WHERE id = 'order-1'")).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM ventas_order_items")).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM ventas_order_events")).scalar_one() == 0
    assert not xml_path.exists()
    assert not cdr_path.exists()

    replacement = _emission(db, environment="PRODUCTION", number=1269)
    assert replacement.id != emission_id


def test_purge_cascades_beta_notes_and_annulments(db: Session):
    from datetime import UTC, date, datetime

    emission = _emission(db)
    item = _item(db, emission)
    credit = FiscalCreditNote(
        tenant_id=TENANT,
        affected_emission_id=emission.id,
        environment="BETA",
        issuer_ruc="20123456789",
        series="FC01",
        number=1,
        currency="PEN",
        reason_code="01",
        reason="TEST",
        affected_document_type="01",
        affected_series=emission.document_series,
        affected_number=emission.document_number,
        total=78,
        snapshot_json="{}",
        payload_hash="hash",
        idempotency_key="credit-1",
    )
    debit = FiscalDebitNote(
        tenant_id=TENANT,
        affected_emission_id=emission.id,
        environment="BETA",
        issuer_ruc="20123456789",
        series="FD01",
        number=1,
        currency="PEN",
        reason_code="01",
        reason="TEST",
        affected_series=emission.document_series,
        affected_number=emission.document_number,
        total=78,
        taxable=66.1,
        igv=11.9,
        mechanism="FULL_REVERSAL",
        snapshot_json="{}",
        payload_hash="hash",
        idempotency_key="debit-1",
    )
    annulment = FiscalAnnulment(
        tenant_id=TENANT,
        original_document_id=emission.id,
        issuer_ruc="20123456789",
        environment="BETA",
        communication_type="RA",
        generation_date=date(2026, 12, 10),
        sequence=1,
        identifier="RA-20261210-1",
        original_document_type="01",
        original_series=emission.document_series,
        original_number=emission.document_number,
        original_issued_at=datetime(2026, 12, 10, tzinfo=UTC),
        original_snapshot_hash="hash",
        original_snapshot_json="{}",
        reason="TEST",
        idempotency_key="annulment-1",
        request_hash="hash",
    )
    db.add_all([credit, debit, annulment])
    db.flush()
    db.add_all(
        [
            FiscalCreditNoteItem(
                tenant_id=TENANT,
                credit_note_id=credit.id,
                emission_item_id=item.id,
                line_number=1,
                description="ITEM",
                adjustment_kind="REVERSAL",
            ),
            FiscalDebitNoteItem(
                tenant_id=TENANT,
                debit_note_id=debit.id,
                emission_item_id=item.id,
                line_number=1,
                description="ITEM",
                taxable=66.1,
                igv=11.9,
                total=78,
                tax_rate=18,
                tax_affectation_code="10",
            ),
        ]
    )
    db.commit()

    emission_purge.purge_beta_emission(db, tenant_id=TENANT, emission_id=emission.id)

    for table in (
        "fiscal_emissions",
        "fiscal_emission_items",
        "fiscal_credit_notes",
        "fiscal_credit_note_items",
        "fiscal_debit_notes",
        "fiscal_debit_note_items",
        "fiscal_annulments",
    ):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_purge_beta_order_removes_order_and_all_emissions(db: Session):
    db.execute(text(
        "INSERT INTO ventas_orders (id, tenant_id, document_type, status, order_date, created_by) "
        "VALUES ('order-1', :tenant, 'FACTURA', 'CANCELLED', '2026-12-10', 'user-1')"
    ), {"tenant": TENANT})
    db.execute(text(
        "INSERT INTO ventas_order_items (id, order_id, description) "
        "VALUES ('order-item-1', 'order-1', 'ITEM')"
    ))
    db.execute(text(
        "INSERT INTO ventas_order_events (id, order_id, to_status) "
        "VALUES ('order-event-1', 'order-1', 'CONFIRMED')"
    ))
    emission = _emission(db)
    _item(db, emission)
    db.commit()

    summary = emission_purge.purge_beta_order(
        db, tenant_id=TENANT, order_id="order-1"
    )

    assert summary["emissions_purged"] == 1
    for table in (
        "ventas_orders",
        "ventas_order_items",
        "ventas_order_events",
        "fiscal_emissions",
        "fiscal_emission_items",
    ):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_purge_beta_order_rejects_orders_with_production_emissions(db: Session):
    db.execute(text(
        "INSERT INTO ventas_orders (id, tenant_id, document_type, status, order_date, created_by) "
        "VALUES ('order-1', :tenant, 'FACTURA', 'CANCELLED', '2026-12-10', 'user-1')"
    ), {"tenant": TENANT})
    emission = _emission(db, environment="PRODUCTION")

    with pytest.raises(emission_purge.EmissionPurgeError, match="BETA"):
        emission_purge.purge_beta_order(db, tenant_id=TENANT, order_id="order-1")

    db.rollback()
    assert db.execute(text("SELECT count(*) FROM ventas_orders")).scalar_one() == 1
    assert db.execute(text("SELECT count(*) FROM fiscal_emissions WHERE id = :id"), {"id": emission.id}).scalar_one() == 1


def test_purge_rejects_production_emission(db: Session):
    emission = _emission(db, environment="PRODUCTION")

    with pytest.raises(emission_purge.EmissionPurgeError, match="BETA"):
        emission_purge.purge_beta_emission(
            db, tenant_id=TENANT, emission_id=emission.id
        )

    db.rollback()
    assert db.get(FiscalEmission, emission.id) is not None


def test_purge_is_tenant_scoped(db: Session):
    emission = _emission(db, tenant_id=OTHER_TENANT)

    with pytest.raises(LookupError):
        emission_purge.purge_beta_emission(
            db, tenant_id=TENANT, emission_id=emission.id
        )

    db.rollback()
    assert db.get(FiscalEmission, emission.id) is not None
