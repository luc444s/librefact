import hashlib
from plugins.ventas.facturacion.backend.models import FiscalDebitNote
def test_idempotency_identity_is_tenant_and_environment_scoped():
    unique=next(x for x in FiscalDebitNote.__table__.constraints if x.name=="uq_debit_note_idempotency")
    assert [c.name for c in unique.columns]==["tenant_id","environment","idempotency_key"]
def test_payload_digest_is_deterministic():
    from plugins.ventas.facturacion.backend.debit_notes.service import canonical
    assert hashlib.sha256(canonical({"b":2,"a":1}).encode()).hexdigest()==hashlib.sha256(canonical({"a":1,"b":2}).encode()).hexdigest()
