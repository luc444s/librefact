"""Destructive acceptance test: a new invoice followed by its debit note.

No existing fiscal document can be supplied to bypass invoice creation.  The
payload is operational input because customer/item creation differs between
installations; it must create one new, uniquely identified order.
"""
import hashlib
import json
import os
import uuid

import httpx
import pytest


def test_new_invoice_and_debit_note_against_real_sunat_beta():
    if os.environ.get("LIBREFACT_REQUIRE_LIVE_SUNAT") != "1":
        pytest.skip("Live SUNAT beta check requires LIBREFACT_REQUIRE_LIVE_SUNAT=1")
    required = (
        "LIBREFACT_API_URL", "LIBREFACT_API_TOKEN", "LIBREFACT_LIVE_ORDER_CREATE_PATH",
        "LIBREFACT_LIVE_ORDER_PAYLOAD_JSON", "LIBREFACT_LIVE_INVOICE_SERIES",
        "LIBREFACT_LIVE_DEBIT_NOTE_SERIES",
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        pytest.fail("Live SUNAT beta prerequisites missing: " + ", ".join(missing))
    assert os.environ.get("LIBREFACT_SUNAT_ENV") == "BETA"

    unique = uuid.uuid4().hex
    payload = json.loads(os.environ["LIBREFACT_LIVE_ORDER_PAYLOAD_JSON"])
    payload["notes"] = f"live-debit-note-{unique}"
    if payload.get("items"):
        payload["items"][0]["description"] = f"Prueba SUNAT nota debito {unique}"
        if "product_code" in payload["items"][0]:
            payload["items"][0]["product_code"] = f"LIVE-{unique[:12]}"
    headers = {"Authorization": f"Bearer {os.environ['LIBREFACT_API_TOKEN']}"}
    with httpx.Client(base_url=os.environ["LIBREFACT_API_URL"].rstrip("/"), headers=headers, timeout=180) as client:
        configured = client.get("/api/v1/plugins/configuracion/billing/document-series", params={"document_type": "NOTA_DEBITO"})
        configured.raise_for_status()
        assert any(
            row["series"] == os.environ["LIBREFACT_LIVE_DEBIT_NOTE_SERIES"] and row["is_active"]
            for row in configured.json()
        ), "La serie NOTA_DEBITO solicitada no está configurada y activa"
        order_response = client.post(os.environ["LIBREFACT_LIVE_ORDER_CREATE_PATH"], json=payload)
        order_response.raise_for_status()
        created_order = order_response.json()
        order_id = created_order["id"]
        confirm_response = client.post(f"/api/v1/plugins/ventas/orders/{order_id}/confirm")
        if confirm_response.is_error:
            # Some operational create endpoints run confirmation/dispatch as
            # part of their workflow. The explicit confirm call still occurs;
            # only an already advanced order may continue.
            assert created_order.get("status") in ("CONFIRMED", "DISPATCHED"), confirm_response.text
        invoice_response = client.post(
            f"/api/v1/plugins/ventas/orders/{order_id}/emit-sunat",
            json={"series": os.environ["LIBREFACT_LIVE_INVOICE_SERIES"]},
        )
        invoice_response.raise_for_status()
        invoice = invoice_response.json()
        assert invoice["status"] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
        assert str(invoice.get("cdr_response_code") or invoice.get("sunat_code")) == "0"
        assert invoice["xml_signed_hash"] and invoice["cdr_zip_hash"]
        invoice_cdr = client.get(f"/api/v1/plugins/ventas/emissions/{invoice['id']}/zip")
        invoice_cdr.raise_for_status()
        invoice_cdr_raw = __import__("base64").b64decode(invoice_cdr.json()["content_base64"])
        assert hashlib.sha256(invoice_cdr_raw).hexdigest() == invoice["cdr_zip_hash"]

        note_headers = {**headers, "Idempotency-Key": f"live-debit-{unique}"}
        note_response = client.post("/api/v1/plugins/ventas/fiscal/debit-notes", headers=note_headers, json={
            "affected_document_id": invoice["id"], "series": os.environ["LIBREFACT_LIVE_DEBIT_NOTE_SERIES"],
            "reason_code": "02", "reason": "AUMENTO EN EL VALOR", "amount": "1.18",
        })
        note_response.raise_for_status()
        note = note_response.json()
        if note["tax_status"] == "UNKNOWN":
            reconciled = client.post(f"/api/v1/plugins/ventas/fiscal/debit-notes/{note['id']}/reconcile")
            reconciled.raise_for_status(); note = reconciled.json()
        assert note["document_type"] == "08" and note["cdr_code"] == "0"
        assert note["tax_status"] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
        assert note["affected_document_id"] == invoice["id"]
        assert str(note["total"]) == "1.18"
        evidence = {"invoice_id": invoice["id"], "invoice": f"{invoice['document_series']}-{invoice['document_number']}",
                    "invoice_cdr": invoice.get("cdr_response_code") or invoice.get("sunat_code"), "invoice_xml_hash": invoice["xml_signed_hash"], "invoice_cdr_hash": invoice["cdr_zip_hash"],
                    "debit_note_id": note["id"], "debit_note": f"{note['series']}-{note['number']}",
                    "reference": f"{note['affected_series']}-{note['affected_number']}", "total": note["total"],
                    "debit_cdr": note["cdr_code"], "xml_hash": note["xml_hash"], "cdr_hash": note["cdr_hash"]}
        for kind in ("xml", "pdf", "cdr"):
            artifact = client.get(f"/api/v1/plugins/ventas/fiscal/debit-notes/{note['id']}/artifacts/{kind}")
            artifact.raise_for_status()
            raw = __import__("base64").b64decode(artifact.json()["content_base64"])
            assert hashlib.sha256(raw).hexdigest() == note[f"{kind}_hash"]
        print("SUNAT_BETA_EVIDENCE=" + json.dumps(evidence, sort_keys=True))
