from __future__ import annotations

from sqlalchemy.orm import Session

from systutor.kernel.realtime import publish

TOPIC = "fiscal.annulments"


def notify_change(
    db: Session,
    *,
    tenant_id: str,
    annulment_id: str,
    tax_status: str,
    transport_status: str,
) -> None:
    publish(
        db,
        tenant_id=tenant_id,
        topic=TOPIC,
        event="annulment.updated",
        payload={
            "annulment_id": annulment_id,
            "tax_status": tax_status,
            "transport_status": transport_status,
        },
    )
