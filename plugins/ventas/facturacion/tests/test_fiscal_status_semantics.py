from __future__ import annotations

import base64
import json

from plugins.ventas.facturacion.backend import fiscal_status
from plugins.ventas.facturacion.backend.credit_notes import service as credit_service
from plugins.ventas.facturacion.backend.debit_notes import service as debit_service
from plugins.ventas.facturacion.tests.credit_note_helpers import (
    accepted_result as credit_accepted_result,
)
from plugins.ventas.facturacion.tests.credit_note_helpers import (
    note as credit_note,
)
from plugins.ventas.facturacion.tests.debit_note_helpers import (
    accepted_result as debit_accepted_result,
)
from plugins.ventas.facturacion.tests.debit_note_helpers import (
    note as debit_note,
)


def test_technical_consultation_without_cdr_is_uncertain_not_rejected():
    result = {
        "success": False,
        "status": "rejected",
        "cdr_code": None,
        "errors": [{"code": "HTTP", "message": "Not Found"}],
    }

    assert fiscal_status.classify_result(result) == fiscal_status.UNCERTAIN


def test_non_numeric_technical_code_is_not_a_fiscal_rejection():
    result = {
        "success": False,
        "status": "rejected",
        "cdr_code": "env:Client",
        "errors": [{"code": "env:Client", "message": "Internal Error"}],
    }

    assert fiscal_status.classify_result(result) == fiscal_status.UNCERTAIN


def test_http_label_is_not_a_fiscal_rejection():
    result = {
        "success": False,
        "status": "rejected",
        "cdr_code": "HTTP",
        "errors": [{"code": "HTTP", "message": "Error Fetching http headers"}],
    }

    assert fiscal_status.classify_result(result) == fiscal_status.UNCERTAIN


def test_non_zero_cdr_code_beats_adapter_accepted_flags():
    result = {
        "success": True,
        "status": "accepted",
        "cdr_code": "2640",
        "cdr_description": "Operacion gratuita, solo debe consignar un monto referencial",
        "cdr_zip_base64": base64.b64encode(b"cdr").decode(),
    }

    assert fiscal_status.classify_result(result) == fiscal_status.REJECTED


def test_fiscal_rejection_requires_a_cdr_with_non_zero_code():
    result = {
        "success": False,
        "status": "rejected",
        "cdr_code": "2500",
        "cdr_zip_base64": base64.b64encode(b"cdr").decode(),
    }

    assert fiscal_status.classify_result(result) == fiscal_status.REJECTED


def test_credit_apply_preserves_accepted_evidence_on_uncertain_consultation(monkeypatch):
    value = credit_note(
        tax_status="ACCEPTED",
        transport_status="DELIVERED",
        response_json=json.dumps(
            {
                "success": True,
                "status": "accepted",
                "cdr_code": "0",
                "cdr_zip_base64": "Q0RS",
            }
        ),
    )

    credit_service._apply_result(
        value,
        {
            "success": False,
            "status": "rejected",
            "cdr_code": None,
            "errors": [{"code": "HTTP", "message": "Not Found"}],
        },
    )

    stored = json.loads(value.response_json)
    assert value.tax_status == "ACCEPTED"
    assert value.transport_status == "DELIVERED"
    assert stored["preserved_accepted"] is True
    assert stored["cdr_code"] == "0"


def test_debit_transport_error_is_unknown_and_never_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(debit_service, "ROOT", tmp_path)
    value = debit_note(tax_status="UNKNOWN", transport_status="RECONCILING")

    debit_service._apply(
        value,
        {
            "success": False,
            "status": "rejected",
            "cdr_code": None,
            "errors": [{"code": "HTTP", "message": "Not Found"}],
        },
    )

    assert value.tax_status == "UNKNOWN"
    assert value.transport_status == "RECONCILING"
    assert value.cdr_code is None


def test_debit_accepted_result_with_artifacts_stays_accepted(monkeypatch, tmp_path):
    monkeypatch.setattr(debit_service, "ROOT", tmp_path)
    value = debit_note(tax_status="UNKNOWN", transport_status="RECONCILING")

    debit_service._apply(value, debit_accepted_result())

    assert value.tax_status == "ACCEPTED"
    assert value.transport_status == "DELIVERED"
    assert value.cdr_code == "0"
    assert value.xml_path and value.cdr_path


def test_credit_accepted_result_with_artifacts_stays_accepted(monkeypatch, tmp_path):
    monkeypatch.setattr(credit_service, "ROOT", tmp_path)
    value = credit_note(tax_status="UNKNOWN", transport_status="RECONCILING")

    credit_service._apply_result(value, credit_accepted_result())

    assert value.tax_status == "ACCEPTED"
    assert value.transport_status == "DELIVERED"
    assert value.cdr_code == "0"
    assert value.xml_path and value.cdr_path
