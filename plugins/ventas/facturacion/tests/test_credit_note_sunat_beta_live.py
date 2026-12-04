import os
import pytest
import httpx


def _repair_or_reconcile(client: httpx.Client, note: dict) -> dict:
    """Use safe status consultation and artifact repair, never re-emission."""
    if note["tax_status"] != "UNKNOWN":
        return note
    repaired = client.post(f"/api/v1/plugins/ventas/fiscal/notes/{note['id']}/repair-artifacts")
    if repaired.status_code == 200:
        return repaired.json()
    reconciled = client.post(f"/api/v1/plugins/ventas/fiscal/notes/{note['id']}/reconcile")
    reconciled.raise_for_status()
    note = reconciled.json()
    if note["tax_status"] == "UNKNOWN":
        repaired = client.post(f"/api/v1/plugins/ventas/fiscal/notes/{note['id']}/repair-artifacts")
        repaired.raise_for_status()
        note = repaired.json()
    return note


def _assert_accepted_note_with_artifacts(client: httpx.Client, note: dict) -> None:
    assert note["environment"] == "BETA" and note["document_type"] == "07"
    assert note["tax_status"] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
    assert note["cdr_code"] == "0"
    assert note["xml_hash"] and note["pdf_hash"] and note["cdr_hash"]
    assert note["has_xml"] and note["has_pdf"] and note["has_cdr"]
    for kind in ("xml", "pdf", "cdr"):
        artifact = client.get(f"/api/v1/plugins/ventas/fiscal/notes/{note['id']}/artifacts/{kind}")
        artifact.raise_for_status()
        assert artifact.json()["content_base64"]


def test_credit_note_against_real_sunat_beta():
    if os.environ.get("LIBREFACT_REQUIRE_LIVE_SUNAT") != "1":
        pytest.skip("Live SUNAT beta check requires LIBREFACT_REQUIRE_LIVE_SUNAT=1")
    existing_note_id = os.environ.get("LIBREFACT_LIVE_EXISTING_NOTE_ID")
    required = (
        ("LIBREFACT_API_URL", "LIBREFACT_API_TOKEN")
        if existing_note_id
        else ("LIBREFACT_LIVE_INVOICE_ID", "LIBREFACT_LIVE_CREDIT_NOTE_SERIES", "LIBREFACT_API_URL", "LIBREFACT_API_TOKEN")
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        pytest.fail("Live SUNAT beta prerequisites missing: " + ", ".join(missing))
    base = os.environ["LIBREFACT_API_URL"].rstrip("/")
    if existing_note_id:
        headers = {"Authorization": f"Bearer {os.environ['LIBREFACT_API_TOKEN']}"}
        with httpx.Client(base_url=base, headers=headers, timeout=120) as client:
            fetched = client.get(f"/api/v1/plugins/ventas/fiscal/notes/{existing_note_id}")
            fetched.raise_for_status()
            _assert_accepted_note_with_artifacts(client, fetched.json())
        return
    idempotency_key = os.environ.get(
        "LIBREFACT_LIVE_IDEMPOTENCY_KEY",
        f"sunat-beta-credit-note-{os.environ['LIBREFACT_LIVE_INVOICE_ID']}",
    )
    headers = {"Authorization": f"Bearer {os.environ['LIBREFACT_API_TOKEN']}", "Idempotency-Key": idempotency_key}
    payload = {"affected_document_id": os.environ["LIBREFACT_LIVE_INVOICE_ID"], "series": os.environ["LIBREFACT_LIVE_CREDIT_NOTE_SERIES"], "reason_code": "01", "reason": "ANULACION DE LA OPERACION"}
    with httpx.Client(base_url=base, headers=headers, timeout=120) as client:
        response = client.post("/api/v1/plugins/ventas/fiscal/credit-notes", json=payload)
        response.raise_for_status()
        created = response.json()
        note = _repair_or_reconcile(client, created)

        # Repeated deterministic key returns the same note, not a new correlativo.
        repeated = client.post("/api/v1/plugins/ventas/fiscal/credit-notes", json=payload)
        repeated.raise_for_status()
        assert repeated.json()["id"] == created["id"]

        fetched = client.get(f"/api/v1/plugins/ventas/fiscal/notes/{note['id']}")
        fetched.raise_for_status()
        _assert_accepted_note_with_artifacts(client, fetched.json())
