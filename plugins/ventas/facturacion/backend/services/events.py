from __future__ import annotations

from sqlalchemy.orm import Session

from systutor.kernel.realtime import publish

TOPIC = "fiscal.emissions"
EVENT = "emission.updated"


def notify_emission_change(
    db: Session,
    *,
    tenant_id: str,
    emission_id: str,
    order_id: str,
    status: str,
    document_type: str | None = None,
    document_series: str | None = None,
    document_number: int | None = None,
) -> None:
    """Publish a tenant-scoped emission change without fiscal payload data."""
    payload = {
        "emission_id": emission_id,
        "order_id": order_id,
        "status": status,
    }
    if document_type is not None:
        payload["document_type"] = document_type
    if document_series is not None:
        payload["document_series"] = document_series
    if document_number is not None:
        payload["document_number"] = document_number
    publish(
        db,
        tenant_id=tenant_id,
        topic=TOPIC,
        event=EVENT,
        payload=payload,
    )
