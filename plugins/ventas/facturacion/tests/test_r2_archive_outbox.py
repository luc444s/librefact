from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import (
    FiscalArtifactArchive,
    FiscalEmission,
)
from plugins.ventas.facturacion.backend.services import artifact_archive

RUC = "20608856197"


@pytest.fixture()
def db(tmp_path):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))"))
        connection.execute(text("INSERT INTO tenants (id, slug) VALUES ('tenant-a', 'body-plus')"))
        connection.execute(text("INSERT INTO tenants (id, slug) VALUES ('tenant-b', 'other')"))
        FiscalArtifactArchive.__table__.create(connection)
    with Session(engine) as session:
        yield session


def _emission(
    *,
    emission_id: str = "emission-1",
    tenant_id: str = "tenant-a",
    number: int = 123,
    environment: str = "PRODUCTION",
    document_type: str = "FACTURA",
) -> FiscalEmission:
    payload = {
        "environment": environment,
        "issuer": {"ruc": RUC},
        "document": {
            "type": "boleta" if document_type == "BOLETA" else "invoice",
            "serie": "B001" if document_type == "BOLETA" else "F001",
            "number": number,
        },
    }
    return FiscalEmission(
        id=emission_id,
        tenant_id=tenant_id,
        order_id="order-1",
        document_type=document_type,
        document_series="B001" if document_type == "BOLETA" else "F001",
        document_number=number,
        status="ACCEPTED",
        environment=environment,
        request_payload=json.dumps(payload),
        xml_path="storage/sunat/xml/a.xml",
        xml_signed_hash="a" * 64,
        xml_size=10,
        cdr_zip_path="storage/sunat/cdr/a.zip",
        cdr_zip_hash="b" * 64,
        cdr_zip_size=20,
        pdf_path="storage/sunat/pdf/a.pdf",
        pdf_hash="c" * 64,
    )


def _write_artifacts(root: Path, emission: FiscalEmission) -> None:
    for relative, content in (
        (emission.xml_path, b"<xml/>"),
        (emission.cdr_zip_path, b"PK\x03\x04cdr"),
        (emission.pdf_path, b"%PDF-1.4\n%%EOF\n"),
    ):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    emission.xml_signed_hash = hashlib.sha256(b"<xml/>").hexdigest()
    emission.cdr_zip_hash = hashlib.sha256(b"PK\x03\x04cdr").hexdigest()
    emission.pdf_hash = hashlib.sha256(b"%PDF-1.4\n%%EOF\n").hexdigest()


def test_flag_off_creates_no_outbox_rows(db, monkeypatch):
    monkeypatch.delenv("LIBREFACT_R2_ARCHIVE_ENABLED", raising=False)
    emission = _emission()

    assert artifact_archive.enqueue_emission_artifacts(db, emission) == 0
    assert artifact_archive.enqueue(db, emission, "XML", emission.xml_path, "a" * 64, 10) is None
    assert db.query(FiscalArtifactArchive).count() == 0


@pytest.mark.parametrize("value", ["1", "true", "YES", "On"])
def test_flag_truthy_values_are_enabled(monkeypatch, value):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", value)
    assert artifact_archive.archive_enabled() is True


@pytest.mark.parametrize("value", ["0", "false", "NO", "off", "invalid", ""])
def test_flag_falsy_or_invalid_values_are_disabled(monkeypatch, value):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", value)
    assert artifact_archive.archive_enabled() is False


def test_enqueue_emission_artifacts_is_idempotent_and_unique(db, tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    emission = _emission()
    _write_artifacts(tmp_path, emission)

    assert artifact_archive.enqueue_emission_artifacts(db, emission) == 3
    assert artifact_archive.enqueue_emission_artifacts(db, emission) == 3
    db.commit()

    rows = db.query(FiscalArtifactArchive).order_by(FiscalArtifactArchive.artifact_kind).all()
    assert [row.artifact_kind for row in rows] == ["CDR", "PDF", "XML"]
    assert all(row.status == "PENDING" and row.attempt_count == 0 for row in rows)
    assert all(row.tenant_id == "tenant-a" and row.entity_type == "FISCAL_EMISSION" for row in rows)
    assert {row.document_type for row in rows} == {"01"}
    assert {row.issuer_ruc for row in rows} == {RUC}
    assert db.query(FiscalArtifactArchive).count() == 3


def test_boleta_normalizes_document_type_to_03(db, tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    emission = _emission(document_type="BOLETA")
    _write_artifacts(tmp_path, emission)

    artifact_archive.enqueue_emission_artifacts(db, emission)
    db.commit()

    rows = db.query(FiscalArtifactArchive).all()
    assert rows and {row.document_type for row in rows} == {"03"}


def test_changed_hash_updates_source_and_resets_to_pending(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    emission = _emission()
    row = artifact_archive.enqueue(db, emission, "PDF", emission.pdf_path, "a" * 64, 100)
    row.status = "ARCHIVED"
    row.object_key = "tutofact/body-plus/PRODUCTION/.../old.pdf"
    row.archived_at = row.updated_at
    db.flush()

    updated = artifact_archive.enqueue(db, emission, "PDF", emission.pdf_path, "d" * 64, 120)

    assert updated.id == row.id
    assert updated.source_hash == "d" * 64
    assert updated.source_size == 120
    assert updated.status == "PENDING"
    assert updated.object_key is None
    assert updated.archived_at is None
    assert updated.attempt_count == 0
    assert db.query(FiscalArtifactArchive).count() == 1


def test_emission_artifact_missing_file_is_not_enqueued(db, tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    emission = _emission()

    assert artifact_archive.enqueue_emission_artifacts(db, emission) == 0
    assert db.query(FiscalArtifactArchive).count() == 0


def test_public_links_only_include_archived_same_tenant_objects(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "https://pub-test.r2.dev/")
    emission = _emission()
    rows = [
        artifact_archive.enqueue(db, emission, "PDF", emission.pdf_path, "a" * 64, 10),
        artifact_archive.enqueue(db, emission, "XML", emission.xml_path, "b" * 64, 10),
    ]
    rows[0].status = "ARCHIVED"
    rows[0].object_key = "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/pdf/a b.pdf"
    rows[1].status = "FAILED"
    rows[1].object_key = "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/xml/a.xml"
    other = _emission(emission_id="emission-2", tenant_id="tenant-b")
    other_row = artifact_archive.enqueue(db, other, "CDR", other.cdr_zip_path, "c" * 64, 10)
    other_row.status = "ARCHIVED"
    other_row.object_key = "tutofact/other/PRODUCTION/20608856197/01/F001-00000123/cdr/a.cdr.xml"
    db.flush()

    links = artifact_archive.public_links_for_emission(
        db, tenant_id="tenant-a", emission_id=emission.id
    )

    assert links["pdf"] == (
        "https://pub-test.r2.dev/tutofact/body-plus/PRODUCTION/20608856197/01/"
        "F001-00000123/pdf/a%20b.pdf"
    )
    assert links["xml"] is None
    assert links["cdr"] is None

    all_links = artifact_archive.public_links_for_emissions(
        db, tenant_id="tenant-a", emission_ids=[emission.id, other.id]
    )
    assert all_links[other.id] == {"pdf": None, "xml": None, "cdr": None}


def test_public_links_are_null_when_disabled_or_missing_base(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "https://pub-test.r2.dev")
    emission = _emission()
    row = artifact_archive.enqueue(db, emission, "PDF", emission.pdf_path, "a" * 64, 10)
    row.status = "ARCHIVED"
    row.object_key = "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/pdf/a.pdf"
    db.flush()

    monkeypatch.delenv("LIBREFACT_R2_PUBLIC_BASE_URL", raising=False)
    assert artifact_archive.public_links_for_emission(
        db, tenant_id="tenant-a", emission_id="emission-1"
    ) == {"pdf": None, "xml": None, "cdr": None}
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "https://pub-test.r2.dev")
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "false")
    assert artifact_archive.public_links_for_emission(
        db, tenant_id="tenant-a", emission_id="emission-1"
    ) == {"pdf": None, "xml": None, "cdr": None}


def test_note_context_keeps_note_entity_type(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    note = SimpleNamespace(
        id="note-1",
        tenant_id="tenant-a",
        environment="BETA",
        issuer_ruc=RUC,
        document_type="07",
        series="FC01",
        number=7,
        xml_path="storage/sunat/credit-notes/x.xml",
        xml_hash="a" * 64,
        tax_status="ACCEPTED",
        transport_status="DELIVERED",
    )

    row = artifact_archive.enqueue(db, note, "XML", note.xml_path, note.xml_hash, 12)
    db.commit()

    assert row.entity_type == "CREDIT_NOTE"
    assert row.document_type == "07"
    assert row.series == "FC01"
    assert row.number == 7
