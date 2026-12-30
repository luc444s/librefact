from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.credit_notes import service as credit_service
from plugins.ventas.facturacion.backend.debit_notes import service as debit_service
from plugins.ventas.facturacion.backend.models import (
    FiscalArtifactArchive,
    FiscalCreditNote,
    FiscalCreditNoteItem,
    FiscalDebitNote,
    FiscalDebitNoteItem,
    FiscalEmission,
    FiscalEmissionItem,
)
from plugins.ventas.facturacion.backend.services import (
    artifact_archive,
    emission_purge,
    emissions,
)
from plugins.ventas.facturacion.tests.credit_note_helpers import (
    accepted_result as credit_result,
)
from plugins.ventas.facturacion.tests.debit_note_helpers import (
    accepted_result as debit_result,
)

RUC = "20608856197"


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))"))
        connection.execute(text("INSERT INTO tenants (id, slug) VALUES ('tenant-1', 'body-plus')"))
        connection.execute(text("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO users (id) VALUES ('user-1')"))
        connection.execute(text("CREATE TABLE ventas_orders (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) NOT NULL, document_type VARCHAR(20), status VARCHAR(20), order_date DATE, created_by VARCHAR(36), document_series VARCHAR(4), document_number INTEGER, document_full_number VARCHAR(20))"))
        connection.execute(text("CREATE TABLE ventas_order_items (id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL, description VARCHAR(255))"))
        connection.execute(text("CREATE TABLE ventas_order_events (id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL, to_status VARCHAR(20))"))
        for model in (
            FiscalEmission,
            FiscalEmissionItem,
            FiscalCreditNote,
            FiscalCreditNoteItem,
            FiscalDebitNote,
            FiscalDebitNoteItem,
            FiscalArtifactArchive,
        ):
            model.__table__.create(connection)
    with Session(engine) as session:
        yield session


def _payload(number: int = 123) -> dict:
    return {
        "tax_authority": {"country": "PE", "code": "SUNAT", "provider": "greenter"},
        "document": {
            "type": "invoice",
            "serie": "F001",
            "number": number,
            "currency": "PEN",
            "issue_date": "2026-12-02",
        },
        "issuer": {"ruc": RUC, "legal_name": "EMISOR SAC", "address": "LIMA"},
        "customer": {
            "document_type": "6",
            "document_number": "20123456789",
            "legal_name": "CLIENTE SAC",
            "address": "LIMA",
        },
        "items": [
            {
                "description": "SERVICIO",
                "quantity": 1,
                "unit_value": 100,
                "subtotal": 100,
                "igv": 18,
                "total": 118,
                "tax_rate": 18,
                "tax_affectation_code": "10",
            }
        ],
        "totals": {"taxable": 100, "igv": 18, "total": 118},
    }


def _cdr_zip() -> str:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(
            "R-20608856197-01-F001-123.xml",
            b"<ApplicationResponse><ResponseCode>0</ResponseCode></ApplicationResponse>",
        )
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _accepted_result() -> dict:
    return {
        "success": True,
        "status": "accepted",
        "cdr_code": "0",
        "cdr_zip_base64": _cdr_zip(),
    }


def _emission(db: Session, tmp_path: Path, monkeypatch) -> FiscalEmission:
    payload = _payload()
    xml_bytes = b"<Invoice><ID>F001-123</ID></Invoice>"
    xml_relative = Path("storage/sunat/xml") / RUC / "01" / "F001-123" / f"{RUC}-01-F001-123.xml"
    xml_target = tmp_path / xml_relative
    xml_target.parent.mkdir(parents=True, exist_ok=True)
    xml_target.write_bytes(xml_bytes)
    emission = FiscalEmission(
        id="emission-1",
        tenant_id="tenant-1",
        order_id="order-1",
        document_type="FACTURA",
        document_series="F001",
        document_number=123,
        status="SENDING",
        environment="PRODUCTION",
        request_payload=json.dumps(payload),
        xml_filename=xml_target.name,
        xml_signed_hash=hashlib.sha256(xml_bytes).hexdigest(),
        xml_path=str(xml_relative),
        xml_size=len(xml_bytes),
        xml_saved_at=datetime.now(UTC),
    )
    db.add(emission)
    db.commit()
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    return emission


def test_accepted_emission_persists_deterministic_pdf_and_enqueues_all_artifacts(
    db, tmp_path, monkeypatch
):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    emission = _emission(db, tmp_path, monkeypatch)

    emissions._apply_adapter_result(emission, _payload(), _accepted_result())
    emissions._safe_enqueue_emission_artifacts(db, emission)
    db.commit()

    assert emission.status == "ACCEPTED"
    expected_pdf = (
        Path("storage/sunat/pdf") / RUC / "01" / "F001-123" / f"{RUC}-01-F001-123.pdf"
    )
    assert emission.pdf_path == str(expected_pdf)
    pdf_bytes = (tmp_path / expected_pdf).read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    assert emission.pdf_hash == hashlib.sha256(pdf_bytes).hexdigest()

    rows = db.query(FiscalArtifactArchive).order_by(FiscalArtifactArchive.artifact_kind).all()
    assert [row.artifact_kind for row in rows] == ["CDR", "PDF", "XML"]
    assert {row.status for row in rows} == {"PENDING"}
    assert {row.entity_id for row in rows} == {emission.id}


def test_rejected_emission_still_persists_pdf_and_queues_present_artifacts(
    db, tmp_path, monkeypatch
):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    emission = _emission(db, tmp_path, monkeypatch)
    result = {
        "success": False,
        "status": "rejected",
        "cdr_code": "2500",
        "cdr_zip_base64": _cdr_zip(),
    }

    emissions._apply_adapter_result(emission, _payload(), result)
    emissions._safe_enqueue_emission_artifacts(db, emission)
    db.commit()

    assert emission.status == "REJECTED"
    assert emission.pdf_path and emission.pdf_hash
    kinds = {row.artifact_kind for row in db.query(FiscalArtifactArchive).all()}
    assert kinds == {"CDR", "PDF", "XML"}


def test_emission_pdf_is_deterministic(tmp_path, monkeypatch):
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    first = SimpleNamespace(id="e1", status="SENDING")
    second = SimpleNamespace(id="e2", status="SENDING")
    emissions._apply_adapter_result(first, _payload(), _accepted_result())
    emissions._apply_adapter_result(second, _payload(), _accepted_result())

    assert first.pdf_hash == second.pdf_hash
    assert first.pdf_path == second.pdf_path


def test_flag_off_emission_and_notes_do_not_create_outbox_rows(db, tmp_path, monkeypatch):
    monkeypatch.delenv("LIBREFACT_R2_ARCHIVE_ENABLED", raising=False)
    emission = _emission(db, tmp_path, monkeypatch)
    emissions._apply_adapter_result(emission, _payload(), _accepted_result())
    emissions._safe_enqueue_emission_artifacts(db, emission)
    assert db.query(FiscalArtifactArchive).count() == 0


def test_credit_note_integration_persists_pdf_and_enqueues_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(credit_service, "ROOT", tmp_path)
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)

    # Use a real SQLite session just for the outbox table.
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO tenants (id) VALUES ('tenant-1')"))
        FiscalArtifactArchive.__table__.create(connection)
    with Session(engine) as db:
        from plugins.ventas.facturacion.tests.credit_note_helpers import (
            note as credit_note,
        )

        value = credit_note(
            id="credit-1",
            tenant_id="tenant-1",
            environment="PRODUCTION",
            issuer_ruc=RUC,
        )
        credit_service._apply_result(value, credit_result())
        assert value.pdf_path and value.xml_path and value.cdr_path
        assert (tmp_path / value.pdf_path).read_bytes().startswith(b"%PDF-")

        credit_service._safe_enqueue_note_artifacts(db, value)
        db.commit()
        rows = db.query(FiscalArtifactArchive).all()
        assert {row.artifact_kind for row in rows} == {"CDR", "PDF", "XML"}
        assert {row.entity_type for row in rows} == {"CREDIT_NOTE"}
        assert {row.document_type for row in rows} == {"07"}


def test_debit_note_integration_persists_pdf_and_enqueues_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(debit_service, "ROOT", tmp_path)
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)

    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO tenants (id) VALUES ('tenant-1')"))
        FiscalArtifactArchive.__table__.create(connection)
    with Session(engine) as db:
        from plugins.ventas.facturacion.tests.debit_note_helpers import (
            note as debit_note,
        )

        value = debit_note(
            id="debit-1",
            tenant_id="tenant-1",
            environment="PRODUCTION",
            issuer_ruc=RUC,
        )
        debit_service._apply(value, debit_result())
        assert value.pdf_path and value.xml_path and value.cdr_path

        debit_service._safe_enqueue_note_artifacts(db, value)
        db.commit()
        rows = db.query(FiscalArtifactArchive).all()
        assert {row.artifact_kind for row in rows} == {"CDR", "PDF", "XML"}
        assert {row.entity_type for row in rows} == {"DEBIT_NOTE"}
        assert {row.document_type for row in rows} == {"08"}


def test_purge_beta_emission_removes_archive_rows_and_pdf(db, tmp_path, monkeypatch):
    monkeypatch.setattr(emission_purge, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(emission_purge, "_STORAGE_ROOT", tmp_path / "storage" / "sunat")
    db.execute(
        text(
            "INSERT INTO ventas_orders (id, tenant_id, document_type, status, order_date, created_by) "
            "VALUES ('order-1', 'tenant-1', 'FACTURA', 'CONFIRMED', '2026-12-01', 'user-1')"
        )
    )
    emission = FiscalEmission(
        id="emission-1",
        tenant_id="tenant-1",
        order_id="order-1",
        document_type="FACTURA",
        document_series="F001",
        document_number=123,
        status="ACCEPTED",
        environment="BETA",
        attempt_count=1,
        request_payload=json.dumps(_payload()),
    )
    db.add(emission)
    db.flush()
    pdf_relative = Path("storage/sunat/pdf") / RUC / "01" / "F001-123" / "doc.pdf"
    pdf_path = tmp_path / pdf_relative
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4")
    emission.pdf_path = str(pdf_relative)
    emission.pdf_hash = hashlib.sha256(b"%PDF-1.4").hexdigest()
    archive = FiscalArtifactArchive(
        tenant_id="tenant-1",
        entity_type="FISCAL_EMISSION",
        entity_id=emission.id,
        environment="BETA",
        issuer_ruc=RUC,
        document_type="01",
        series="F001",
        number=123,
        artifact_kind="PDF",
        source_path=str(pdf_relative),
        source_hash=emission.pdf_hash,
        source_size=8,
        status="PENDING",
    )
    db.add(archive)
    db.commit()

    emission_purge.purge_beta_emission(db, tenant_id="tenant-1", emission_id="emission-1")
    db.commit()

    assert db.query(FiscalArtifactArchive).count() == 0
    assert not pdf_path.exists()
