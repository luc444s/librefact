from __future__ import annotations

from plugins.ventas.facturacion.backend.services import events


def _capture_publish(monkeypatch):
    calls = []

    def fake_publish(db, **kwargs):
        calls.append((db, kwargs))

    monkeypatch.setattr(events, "publish", fake_publish)
    return calls


def test_notify_emission_change_publishes_expected_topic_and_payload(monkeypatch):
    calls = _capture_publish(monkeypatch)
    db = object()

    events.notify_emission_change(
        db,
        tenant_id="tenant-1",
        emission_id="emission-1",
        order_id="order-1",
        status="ACCEPTED",
        document_type="FACTURA",
        document_series="F001",
        document_number=42,
    )

    assert calls == [
        (
            db,
            {
                "tenant_id": "tenant-1",
                "topic": "fiscal.emissions",
                "event": "emission.updated",
                "payload": {
                    "emission_id": "emission-1",
                    "order_id": "order-1",
                    "status": "ACCEPTED",
                    "document_type": "FACTURA",
                    "document_series": "F001",
                    "document_number": 42,
                },
            },
        )
    ]


def test_notify_emission_change_omits_unknown_document_fields(monkeypatch):
    calls = _capture_publish(monkeypatch)
    db = object()

    events.notify_emission_change(
        db,
        tenant_id="tenant-2",
        emission_id="emission-2",
        order_id="order-2",
        status="UNKNOWN",
    )

    payload = calls[0][1]["payload"]
    assert payload == {
        "emission_id": "emission-2",
        "order_id": "order-2",
        "status": "UNKNOWN",
    }
    # The event must never leak fiscal artifacts or the stored request payload.
    assert "request_payload" not in payload
    assert "xml_path" not in payload
    assert "cdr_zip_base64" not in payload
