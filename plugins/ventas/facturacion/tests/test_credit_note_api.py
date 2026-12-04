from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.tests.credit_note_helpers import note, accepted_result

def test_accepted_result_keeps_separate_states(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note(); service._apply_result(value, accepted_result())
    assert value.transport_status == "DELIVERED" and value.tax_status == "ACCEPTED"
    assert (tmp_path / value.pdf_path).read_bytes().startswith(b"%PDF")

def test_reason_catalog_first_cut():
    assert service.RESERVED_TAX_STATUSES == ("PENDING", "UNKNOWN", "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")

def test_read_model_exposes_environment_hashes_and_artifact_presence(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    from plugins.ventas.facturacion.backend.credit_notes.schemas import CreditNoteRead
    from plugins.ventas.facturacion.backend.models import FiscalCreditNote

    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = FiscalCreditNote(
        id="note-1", tenant_id="tenant-1", affected_emission_id="emission-1",
        environment="BETA", issuer_ruc="20123456789", document_type="07",
        series="FC01", number=1, currency="PEN", reason_code="01",
        reason="ANULACION DE LA OPERACION", affected_document_type="01",
        affected_series="F001", affected_number=1, total=118.0,
        snapshot_json="{}", payload_hash="a" * 64, idempotency_key="key",
        transport_status="SENDING", attempt_count=0,
    )
    service._apply_result(value, accepted_result())
    value.created_at = datetime.now(UTC)

    read = CreditNoteRead.model_validate(value)

    assert read.environment == "BETA"
    assert read.document_type == "07"
    assert read.xml_hash and read.pdf_hash and read.cdr_hash
    assert read.has_xml and read.has_pdf and read.has_cdr


def test_boleta_uses_sunat_type_03_and_b_series():
    from types import SimpleNamespace

    import pytest

    emission = SimpleNamespace(document_type="BOLETA")
    assert service._affected_sunat_type(emission) == "03"
    service._validate_affected_series(emission, "B001")
    with pytest.raises(ValueError):
        service._validate_affected_series(emission, "F001")


def test_factura_keeps_sunat_type_01_and_f_series():
    from types import SimpleNamespace

    import pytest

    emission = SimpleNamespace(document_type="FACTURA")
    assert service._affected_sunat_type(emission) == "01"
    service._validate_affected_series(emission, "F001")
    with pytest.raises(ValueError):
        service._validate_affected_series(emission, "B001")


def test_credit_note_payload_for_boleta_references_type_03():
    from decimal import Decimal
    from types import SimpleNamespace

    from plugins.ventas.facturacion.backend.credit_notes.calculation import Adjustment, LineEffect

    emission = SimpleNamespace(document_type="BOLETA", document_series="B001", document_number=5)
    snapshot = {
        "document": {"currency": "PEN", "serie": "B001", "number": 5, "type": "boleta"},
        "issuer": {"ruc": "20123456789"},
        "customer": {"document_type": "1", "document_number": "20203030", "legal_name": "CLIENTE"},
        "totals": {"taxable": 100, "igv": 18, "total": 118},
    }
    effect = LineEffect(
        source_item_id="item-1",
        line_number=1,
        description="Ajuste",
        quantity=Decimal("1"),
        unit_value=Decimal("100"),
        taxable=Decimal("100"),
        igv=Decimal("18"),
        total=Decimal("118"),
        tax_rate=Decimal("18"),
        tax_affectation_code="10",
        adjustment_kind="FULL_REVERSAL",
    )
    adjustment = Adjustment(
        mechanism="GLOBAL_AMOUNT",
        total=Decimal("118"),
        taxable=Decimal("100"),
        igv=Decimal("18"),
        line_effects=(effect,),
    )
    payload = service._adapter_payload(
        snapshot=snapshot,
        emission=emission,
        environment="BETA",
        series="B001",
        number=1,
        request={"reason_code": "01", "reason": "ANULACION"},
        adjustment=adjustment,
    )
    assert payload["reference"]["document_type"] == "03"
    assert payload["document"]["type"] == "credit_note"
