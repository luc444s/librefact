import base64
import hashlib
from types import SimpleNamespace

import pytest

from plugins.fiscal_annulments.backend.errors import AnnulmentConflict
from plugins.fiscal_annulments.backend.services import annulments
from plugins.fiscal_annulments.backend.services import adapter_client


def item(**overrides):
    values = dict(tenant_id="tenant-a", transport_status="PENDING", tax_status="PENDING",
                  signed_xml_base64=None, xml_hash=None, ticket=None, cdr_zip_base64=None,
                  cdr_hash=None, cdr_code=None, cdr_description=None, cdr_observations_json=None)
    values.update(overrides); return SimpleNamespace(**values)


def test_signed_xml_hash_is_verified_before_prepared():
    value = item(); raw = b"<signed/>"
    annulments.apply_prepared(value, base64.b64encode(raw).decode(), hashlib.sha256(raw).hexdigest())
    assert value.transport_status == "PREPARED"
    with pytest.raises(AnnulmentConflict):
        annulments.apply_prepared(item(), base64.b64encode(raw).decode(), "0" * 64)


def test_ticket_is_pending_not_acceptance(monkeypatch):
    value = item(xml_hash="a" * 64)
    monkeypatch.setattr("plugins.fiscal_queue.backend.services.queue.enqueue_annulment_ticket", lambda db, entity: object())
    annulments.apply_submission(object(), value, {"ticket": "TICKET-1"})
    assert value.ticket == "TICKET-1" and value.tax_status == "PENDING"


def test_cdr_hash_and_terminal_acceptance():
    value = item(); raw = b"cdr"
    annulments.apply_cdr(value, {"cdr_zip_base64": base64.b64encode(raw).decode(), "code": "0", "observations": []})
    assert value.cdr_hash == hashlib.sha256(raw).hexdigest()
    assert value.tax_status == "ACCEPTED"


def test_adapter_calls_are_tenant_scoped(monkeypatch):
    seen = {}
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"success": True}
    def post(url, **kwargs): seen.update(kwargs); return Response()
    monkeypatch.setattr(adapter_client.httpx, "post", post)
    adapter_client.status({}, "T", tenant_id="tenant-a")
    assert seen["headers"]["X-LibreFact-Tenant"] == "tenant-a"


def test_ambiguous_send_is_never_retried_by_client(monkeypatch):
    calls = 0
    def post(*args, **kwargs):
        nonlocal calls; calls += 1; raise adapter_client.httpx.ReadTimeout("lost")
    monkeypatch.setattr(adapter_client.httpx, "post", post)
    with pytest.raises(adapter_client.AmbiguousTransportError):
        adapter_client.send({}, "eA==", "hash", tenant_id="tenant-a")
    assert calls == 1


def test_same_prepared_entity_cannot_be_prepared_or_resent():
    with pytest.raises(AnnulmentConflict):
        annulments.apply_prepared(item(transport_status="SENDING"), "eA==", hashlib.sha256(b"x").hexdigest())
