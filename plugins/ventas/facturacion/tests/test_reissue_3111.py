from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from plugins.ventas.facturacion.backend.models import FiscalEmission
from plugins.ventas.facturacion.backend.services import (
    adapter_client,
    emissions,
    reissue,
)

TENANT = "tenant-1"
RUC = "20123456789"


def _invoice_xml(
    *,
    tax_amount: str = "0.00",
    taxable: str = "10.00",
    affectation: str = "15",
    scheme_id: str = "9996",
    line_tag: str = "InvoiceLine",
    number: int = 1,
) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>B001-{number}</cbc:ID>
  <cbc:InvoiceTypeCode>03</cbc:InvoiceTypeCode>
  <cac:AccountingSupplierParty><cac:Party><cac:PartyIdentification>
    <cbc:ID>{RUC}</cbc:ID>
  </cac:PartyIdentification></cac:Party></cac:AccountingSupplierParty>
  <cac:{line_tag}>
    <cac:TaxTotal><cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="PEN">{taxable}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="PEN">{tax_amount}</cbc:TaxAmount>
      <cac:TaxCategory>
        <cbc:TaxExemptionReasonCode>{affectation}</cbc:TaxExemptionReasonCode>
        <cac:TaxScheme><cbc:ID>{scheme_id}</cbc:ID><cbc:Name>GRA</cbc:Name></cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal></cac:TaxTotal>
  </cac:{line_tag}>
</Invoice>""".encode("utf-8")


def _cdr_zip(response_code: str = "3111") -> bytes:
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ApplicationResponse xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ReferenceID>B001-1</cbc:ReferenceID>
  <cac:DocumentResponse><cac:Response>
    <cbc:ResponseCode>{response_code}</cbc:ResponseCode>
    <cbc:Description>3111 - Tributo 9996 TaxAmount 0.00</cbc:Description>
  </cac:Response></cac:DocumentResponse>
</ApplicationResponse>""".encode("utf-8")
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"R-{RUC}-03-B001-1.xml", xml)
    return buffer.getvalue()


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    FiscalEmission.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture()
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(reissue, "_PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(emissions, "_PROJECT_ROOT", tmp_path)
    monkeypatch.delenv(reissue.ALLOW_SAME_CORRELATIVE_ENV, raising=False)
    monkeypatch.delenv(reissue.MAX_AGE_ENV, raising=False)
    monkeypatch.setattr(emissions, "_notify_change", lambda *_args, **_kwargs: None)
    return tmp_path


def _write_storage(project, xml_bytes: bytes, cdr_bytes: bytes | None = None):
    xml_rel = f"storage/sunat/xml/{RUC}/03/B001-1/{RUC}-03-B001-1.xml"
    xml_path = project / xml_rel
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    xml_path.write_bytes(xml_bytes)
    cdr_rel = f"storage/sunat/cdr/{RUC}/03/B001-1/{RUC}-03-B001-1.zip"
    cdr_path = project / cdr_rel
    if cdr_bytes is not None:
        cdr_path.parent.mkdir(parents=True, exist_ok=True)
        cdr_path.write_bytes(cdr_bytes)
    return xml_rel, cdr_rel


def _emission(
    db,
    project,
    *,
    number: int = 1,
    status: str = "REJECTED",
    document_type: str = "BOLETA",
    cdr_code: str = "3111",
    cdr_description: str = "3111 - Tributo 9996 TaxAmount 0.00",
    xml_bytes: bytes | None = None,
    with_cdr: bool = True,
    attempt_count: int = 1,
    age_hours: int = 1,
    **overrides,
):
    if xml_bytes is None:
        xml_bytes = _invoice_xml()
    xml_rel, cdr_rel = _write_storage(project, xml_bytes, _cdr_zip(cdr_code) if with_cdr else None)
    now = datetime.now(UTC) - timedelta(hours=age_hours)
    payload = {
        "environment": "BETA",
        "document": {"type": "boleta", "serie": "B001", "number": number, "currency": "PEN"},
        "issuer": {"ruc": RUC},
        "items": [{"description": "Gratis", "quantity": 1, "unit_value": 10, "tax_affectation_code": "15"}],
        "totals": {"taxable": 10, "igv": 0, "total": 10},
    }
    values = {
        "tenant_id": TENANT,
        "order_id": f"order-{number}",
        "document_type": document_type,
        "document_series": "B001",
        "document_number": number,
        "status": status,
        "environment": "BETA",
        "cdr_response_code": cdr_code,
        "cdr_description": cdr_description,
        "cdr_observations_json": json.dumps(
            [{"code": "9996", "message": "Tributo 9996 TaxAmount 0.00"}]
        ),
        "xml_path": xml_rel,
        "xml_signed_hash": hashlib.sha256(xml_bytes).hexdigest(),
        "xml_filename": f"{RUC}-03-B001-{number}",
        "xml_size": len(xml_bytes),
        "cdr_zip_path": cdr_rel if with_cdr else None,
        "cdr_zip_hash": hashlib.sha256(_cdr_zip(cdr_code)).hexdigest() if with_cdr else None,
        "cdr_zip_size": len(_cdr_zip(cdr_code)) if with_cdr else None,
        "request_payload": json.dumps(payload),
        "attempt_count": attempt_count,
        "last_attempt_at": now,
        "created_at": now,
        "updated_at": now,
        "total_amount": 10,
    }
    values.update(overrides)
    emission = FiscalEmission(**values)
    db.add(emission)
    db.commit()
    return emission


def test_inspect_eligible_3111_free_line_is_ready_and_does_not_mutate(db, project):
    emission = _emission(db, project)
    inspection = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=True, allow_same_correlative=True
    )
    assert inspection["eligible"] is True
    assert inspection["ready"] is True
    assert inspection["blocked"] is False
    assert inspection["reasons"] == []
    assert emission.status == "REJECTED"


@pytest.mark.parametrize("cdr_code", ["2640", "3110", "0"])
def test_other_codes_are_not_eligible(db, project, cdr_code):
    emission = _emission(db, project, number=10, cdr_code=cdr_code)
    inspection = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=True, allow_same_correlative=True
    )
    assert inspection["eligible"] is False
    assert any("CDR" in reason for reason in inspection["reasons"])


def test_xml_without_zero_tax_evidence_is_not_eligible(db, project):
    emission = _emission(
        db, project, number=20, xml_bytes=_invoice_xml(tax_amount="1.80")
    )
    inspection = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=True, allow_same_correlative=True
    )
    assert inspection["eligible"] is False
    assert any("9996" in reason for reason in inspection["reasons"])


def test_missing_confirm_or_config_is_reported_as_blocked(db, project):
    emission = _emission(db, project, number=30)
    no_confirm = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=False, allow_same_correlative=True
    )
    assert no_confirm["eligible"] is True
    assert no_confirm["ready"] is False
    assert any("confirm_reuse_correlative" in reason for reason in no_confirm["reasons"])

    no_config = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=True, allow_same_correlative=False
    )
    assert no_config["ready"] is False
    assert any("LIBREFACT_REISSUE_3111_ALLOW_SAME_CORRELATIVE" in reason for reason in no_config["reasons"])


def test_old_emissions_exceed_max_age(db, project):
    emission = _emission(db, project, number=40, age_hours=100)
    inspection = reissue.inspect_reissue_3111(
        db, emission, confirm_reuse_correlative=True, allow_same_correlative=True
    )
    assert inspection["eligible"] is False
    assert any("plazo" in reason for reason in inspection["reasons"])


def test_dry_run_does_not_modify_db_files_or_call_adapter(db, project, monkeypatch):
    monkeypatch.setenv(reissue.ALLOW_SAME_CORRELATIVE_ENV, "1")
    emission = _emission(db, project, number=50)
    xml_before = (project / emission.xml_path).read_bytes()
    monkeypatch.setattr(
        adapter_client,
        "sign_document",
        lambda *_args, **_kwargs: pytest.fail("dry-run must not sign"),
    )
    monkeypatch.setattr(
        adapter_client,
        "send_signed_document",
        lambda *_args, **_kwargs: pytest.fail("dry-run must not send"),
    )
    before = (
        emission.status,
        emission.xml_path,
        emission.xml_signed_hash,
        emission.cdr_zip_path,
        emission.cdr_response_code,
        emission.attempt_count,
        emission.request_payload,
    )
    result = reissue.dry_run_reissue_3111(
        db,
        tenant_id=TENANT,
        limit=5,
        confirm_reuse_correlative=True,
    )
    assert result["dry_run"] is True
    assert result["processed"] == 0
    assert any(item["emission_id"] == emission.id for item in result["results"])
    assert any(item["emission_id"] == emission.id for item in result["candidates"])
    db.rollback()
    refreshed = db.get(FiscalEmission, emission.id)
    after = (
        refreshed.status,
        refreshed.xml_path,
        refreshed.xml_signed_hash,
        refreshed.cdr_zip_path,
        refreshed.cdr_response_code,
        refreshed.attempt_count,
        refreshed.request_payload,
    )
    assert after == before
    assert (project / emission.xml_path).read_bytes() == xml_before
    assert not (project / "storage" / "sunat" / "audit").exists()


def test_live_without_confirm_or_config_is_conflict(db, project):
    emission = _emission(db, project, number=60)
    with pytest.raises(reissue.ReissueConflictError):
        reissue.reissue_3111(db, emission, confirm_reuse_correlative=False)
    with pytest.raises(reissue.ReissueConflictError):
        reissue.reissue_3111(db, emission, confirm_reuse_correlative=True)
    assert emission.status == "REJECTED"


def test_reissue_archives_artifacts_and_regenerates_corrected_xml(db, project, monkeypatch):
    monkeypatch.setenv(reissue.ALLOW_SAME_CORRELATIVE_ENV, "1")
    emission = _emission(db, project, number=70)
    original_payload = emission.request_payload
    original_total = emission.total_amount
    old_xml = (project / emission.xml_path).read_bytes()
    old_cdr = (project / emission.cdr_zip_path).read_bytes()

    corrected = _invoice_xml(tax_amount="0.47", taxable="2.60", number=70)
    corrected_hash = hashlib.sha256(corrected).hexdigest()
    monkeypatch.setattr(
        adapter_client,
        "sign_document",
        lambda payload: {
            "xml_base64": base64.b64encode(corrected).decode(),
            "xml_signed_hash": corrected_hash,
            "xml_filename": f"{RUC}-03-B001-70",
        },
    )

    def send(payload, xml_base64, xml_hash):
        assert base64.b64decode(xml_base64) == corrected
        assert xml_hash == corrected_hash
        assert payload["document"]["serie"] == "B001"
        assert payload["document"]["number"] == 70
        return {
            "success": True,
            "status": "accepted",
            "cdr_code": "0",
            "xml_filename": f"{RUC}-03-B001-70",
            "xml_signed_hash": corrected_hash,
        }

    monkeypatch.setattr(adapter_client, "send_signed_document", send)

    result = reissue.reissue_3111(db, emission, confirm_reuse_correlative=True)

    assert result["reissued"] is True
    assert result["status"] == "ACCEPTED"
    refreshed = db.get(FiscalEmission, emission.id)
    assert refreshed.status == "ACCEPTED"
    assert refreshed.attempt_count == 2
    assert refreshed.request_payload == original_payload
    assert float(refreshed.total_amount) == float(original_total)
    assert (project / refreshed.xml_path).read_bytes() == corrected

    audit_root = project / "storage" / "sunat" / "audit" / "rejected" / emission.id
    metadata = json.loads((audit_root / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["cdr_response_code"] == "3111"
    assert metadata["emission_id"] == emission.id
    archived_xml = list(audit_root.glob("*.xml"))
    archived_cdr = list(audit_root.glob("*.zip"))
    assert len(archived_xml) == 1 and archived_xml[0].read_bytes() == old_xml
    assert len(archived_cdr) == 1 and archived_cdr[0].read_bytes() == old_cdr


def test_second_reissue_is_idempotent_and_does_not_resend(db, project, monkeypatch):
    monkeypatch.setenv(reissue.ALLOW_SAME_CORRELATIVE_ENV, "1")
    emission = _emission(db, project, number=80)
    corrected = _invoice_xml(tax_amount="0.47", taxable="2.60", number=80)
    corrected_hash = hashlib.sha256(corrected).hexdigest()
    calls = {"sign": 0, "send": 0}

    def sign(payload):
        calls["sign"] += 1
        return {
            "xml_base64": base64.b64encode(corrected).decode(),
            "xml_signed_hash": corrected_hash,
            "xml_filename": f"{RUC}-03-B001-80",
        }

    def send(_payload, _xml, _hash):
        calls["send"] += 1
        return {
            "success": True,
            "status": "accepted",
            "cdr_code": "0",
            "xml_filename": f"{RUC}-03-B001-80",
            "xml_signed_hash": corrected_hash,
        }

    monkeypatch.setattr(adapter_client, "sign_document", sign)
    monkeypatch.setattr(adapter_client, "send_signed_document", send)

    first = reissue.reissue_3111(db, emission, confirm_reuse_correlative=True)
    assert first["reissued"] is True
    calls_after_first = dict(calls)

    with pytest.raises(reissue.ReissueConflictError):
        reissue.reissue_3111(db, emission, confirm_reuse_correlative=True)

    assert calls == calls_after_first
    assert db.get(FiscalEmission, emission.id).status == "ACCEPTED"


def test_lock_not_acquired_is_a_noop(db, project, monkeypatch):
    monkeypatch.setenv(reissue.ALLOW_SAME_CORRELATIVE_ENV, "1")
    emission = _emission(db, project, number=90)
    monkeypatch.setattr(reissue, "_try_acquire_lock", lambda _db, _id: False)
    monkeypatch.setattr(
        adapter_client,
        "send_signed_document",
        lambda *_args, **_kwargs: pytest.fail("locked emission must not send"),
    )
    result = reissue.reissue_3111(db, emission, confirm_reuse_correlative=True)
    assert result["reissued"] is False
    assert "bloqueada" in result["reason"].lower()
    assert emission.status == "REJECTED"
