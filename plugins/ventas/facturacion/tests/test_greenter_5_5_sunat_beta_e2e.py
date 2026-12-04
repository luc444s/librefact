"""Destructive Greenter 5.5 acceptance: fresh SUNAT beta 01, 07 and 08."""
import base64
import hashlib
import json
import os
import uuid

import httpx
import pytest


def _required():
    names = (
        "LIBREFACT_API_URL", "LIBREFACT_API_TOKEN", "LIBREFACT_LIVE_ORDER_CREATE_PATH",
        "LIBREFACT_LIVE_ORDER_PAYLOAD_JSON", "LIBREFACT_LIVE_INVOICE_SERIES",
        "LIBREFACT_LIVE_CREDIT_NOTE_SERIES", "LIBREFACT_LIVE_DEBIT_NOTE_SERIES",
    )
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        pytest.fail("Live SUNAT beta prerequisites missing: " + ", ".join(missing))


def _new_invoice(client, marker):
    payload = json.loads(os.environ["LIBREFACT_LIVE_ORDER_PAYLOAD_JSON"])
    payload["notes"] = marker
    if payload.get("items"):
        payload["items"][0]["description"] = marker
        if "product_code" in payload["items"][0]:
            payload["items"][0]["product_code"] = marker[-16:]
    response = client.post(os.environ["LIBREFACT_LIVE_ORDER_CREATE_PATH"], json=payload)
    response.raise_for_status()
    order = response.json()
    confirmed = client.post(f"/api/v1/plugins/ventas/orders/{order['id']}/confirm")
    if confirmed.is_error:
        assert order.get("status") in ("CONFIRMED", "DISPATCHED"), confirmed.text
    emitted = client.post(
        f"/api/v1/plugins/ventas/orders/{order['id']}/emit-sunat",
        json={"series": os.environ["LIBREFACT_LIVE_INVOICE_SERIES"]},
    )
    emitted.raise_for_status()
    invoice = emitted.json()
    assert invoice["status"] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
    assert str(invoice.get("cdr_response_code") or invoice.get("sunat_code")) == "0"
    assert invoice["xml_signed_hash"] and invoice["cdr_zip_hash"]
    artifact = client.get(f"/api/v1/plugins/ventas/emissions/{invoice['id']}/zip")
    artifact.raise_for_status()
    raw = base64.b64decode(artifact.json()["content_base64"])
    assert hashlib.sha256(raw).hexdigest() == invoice["cdr_zip_hash"]
    return invoice


def _accepted_note(client, path, artifact_path, payload, key, document_type):
    response = client.post(path, headers={"Idempotency-Key": key}, json=payload)
    response.raise_for_status()
    note = response.json()
    if note["tax_status"] == "UNKNOWN":
        reconciled = client.post(f"{artifact_path}/{note['id']}/reconcile")
        reconciled.raise_for_status()
        note = reconciled.json()
    assert note["document_type"] == document_type and note["cdr_code"] == "0"
    assert note["tax_status"] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
    for kind in ("xml", "pdf", "cdr"):
        artifact = client.get(f"{artifact_path}/{note['id']}/artifacts/{kind}")
        artifact.raise_for_status()
        raw = base64.b64decode(artifact.json()["content_base64"])
        assert hashlib.sha256(raw).hexdigest() == note[f"{kind}_hash"]
    return note


def test_fresh_01_07_08_are_accepted_by_real_sunat_beta():
    if os.environ.get("LIBREFACT_REQUIRE_LIVE_SUNAT") != "1":
        pytest.skip("Live SUNAT beta check requires LIBREFACT_REQUIRE_LIVE_SUNAT=1")
    _required()
    assert os.environ.get("LIBREFACT_SUNAT_ENV", "").upper() == "BETA"
    run = uuid.uuid4().hex
    headers = {"Authorization": f"Bearer {os.environ['LIBREFACT_API_TOKEN']}"}
    with httpx.Client(base_url=os.environ["LIBREFACT_API_URL"].rstrip("/"), headers=headers, timeout=180) as client:
        credit_invoice = _new_invoice(client, f"greenter-5.5-credit-{run}")
        credit = _accepted_note(client, "/api/v1/plugins/ventas/fiscal/credit-notes", "/api/v1/plugins/ventas/fiscal/notes", {
            "affected_document_id": credit_invoice["id"], "series": os.environ["LIBREFACT_LIVE_CREDIT_NOTE_SERIES"],
            "reason_code": "01", "reason": "ANULACION DE LA OPERACION",
        }, f"greenter-5.5-credit-{run}", "07")
        debit_invoice = _new_invoice(client, f"greenter-5.5-debit-{run}")
        debit = _accepted_note(client, "/api/v1/plugins/ventas/fiscal/debit-notes", "/api/v1/plugins/ventas/fiscal/debit-notes", {
            "affected_document_id": debit_invoice["id"], "series": os.environ["LIBREFACT_LIVE_DEBIT_NOTE_SERIES"],
            "reason_code": "02", "reason": "AUMENTO EN EL VALOR", "amount": "1.18",
        }, f"greenter-5.5-debit-{run}", "08")
        evidence = {
            "01": [{"id": i["id"], "document": f"{i['document_series']}-{i['document_number']}", "cdr": "0", "xml_hash": i["xml_signed_hash"], "cdr_hash": i["cdr_zip_hash"]} for i in (credit_invoice, debit_invoice)],
            "07": {"id": credit["id"], "document": f"{credit['series']}-{credit['number']}", "reference": f"{credit_invoice['document_series']}-{credit_invoice['document_number']}", "cdr": credit["cdr_code"], "xml_hash": credit["xml_hash"], "cdr_hash": credit["cdr_hash"]},
            "08": {"id": debit["id"], "document": f"{debit['series']}-{debit['number']}", "reference": f"{debit_invoice['document_series']}-{debit_invoice['document_number']}", "cdr": debit["cdr_code"], "xml_hash": debit["xml_hash"], "cdr_hash": debit["cdr_hash"]},
        }
        print("SUNAT_BETA_GREENTER_5_5_EVIDENCE=" + json.dumps(evidence, sort_keys=True))
