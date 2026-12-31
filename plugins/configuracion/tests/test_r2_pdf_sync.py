from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.configuracion.backend.r2_archive_router import post_r2_archive_sync_pdfs
from plugins.ventas.facturacion.backend.models import (
    FiscalArtifactArchive,
    FiscalEmission,
)
from plugins.ventas.facturacion.backend.services import artifact_archive, emissions

RUC = "20608856197"
TENANT_A = SimpleNamespace(current_tenant_id="tenant-a")
TENANT_B = SimpleNamespace(current_tenant_id="tenant-b")


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO tenants (id) VALUES ('tenant-a')"))
        connection.execute(text("INSERT INTO tenants (id) VALUES ('tenant-b')"))
        FiscalEmission.__table__.create(connection)
        FiscalArtifactArchive.__table__.create(connection)
    with Session(engine) as session:
        yield session


def _emission(
    *,
    emission_id: str,
    tenant_id: str = "tenant-a",
    status: str = "ACCEPTED",
    number: int = 123,
) -> FiscalEmission:
    payload = {
        "environment": "PRODUCTION",
        "issuer": {"ruc": RUC, "legal_name": "EMISOR SAC"},
        "customer": {"legal_name": "CLIENTE SAC", "document_number": "20123456789"},
        "document": {"type": "invoice", "serie": "F001", "number": number},
        "items": [
            {
                "description": "SERVICIO",
                "quantity": 1,
                "unit_value": 100,
                "igv": 18,
                "total": 118,
            }
        ],
        "totals": {"taxable": 100, "igv": 18, "total": 118},
    }
    return FiscalEmission(
        id=emission_id,
        tenant_id=tenant_id,
        order_id=f"order-{emission_id}",
        document_type="FACTURA",
        document_series="F001",
        document_number=number,
        status=status,
        environment="PRODUCTION",
        request_payload=json.dumps(payload),
        xml_path="storage/sunat/xml/a.xml",
        xml_signed_hash="a" * 64,
        cdr_zip_path="storage/sunat/cdr/a.zip",
        cdr_zip_hash="b" * 64,
    )


def test_sync_pdfs_generates_legacy_pdf_and_enqueues_only_pdf(db, tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    legacy = _emission(emission_id="legacy-a", number=10)
    other = _emission(emission_id="legacy-b", tenant_id="tenant-b", number=20)
    db.add_all([legacy, other])
    db.commit()

    result = post_r2_archive_sync_pdfs(tenant_context=TENANT_A, db=db)

    assert result.model_dump() == {"scanned": 1, "generated": 1, "queued": 1, "skipped": 0}
    assert legacy.pdf_path and legacy.pdf_hash
    pdf = (tmp_path / legacy.pdf_path).read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert hashlib.sha256(pdf).hexdigest() == legacy.pdf_hash
    assert other.pdf_path is None

    rows = db.query(FiscalArtifactArchive).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.tenant_id == "tenant-a"
    assert row.entity_id == "legacy-a"
    assert row.artifact_kind == "PDF"
    assert row.status == "PENDING"
    assert row.public_token and len(row.public_token) == 32

    again = post_r2_archive_sync_pdfs(tenant_context=TENANT_A, db=db)
    assert again.model_dump() == {"scanned": 1, "generated": 0, "queued": 0, "skipped": 0}
    assert db.query(FiscalArtifactArchive).count() == 1


def test_sync_pdfs_skips_non_final_emissions(db, tmp_path, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setattr(artifact_archive, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    db.add(_emission(emission_id="sending-a", status="SENDING", number=30))
    db.commit()

    result = post_r2_archive_sync_pdfs(tenant_context=TENANT_A, db=db)

    assert result.model_dump() == {"scanned": 0, "generated": 0, "queued": 0, "skipped": 0}
    assert db.query(FiscalArtifactArchive).count() == 0


def test_sync_pdfs_requires_archive_flag(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "false")
    with pytest.raises(HTTPException) as error:
        post_r2_archive_sync_pdfs(tenant_context=TENANT_A, db=db)
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "R2_ARCHIVING_DISABLED"
