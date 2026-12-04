from types import SimpleNamespace

from plugins.fiscal_queue.backend.services import executor


class Db:
    def __init__(self, item): self.item = item
    def scalar(self, statement): return self.item
    def execute(self, *args, **kwargs): return None


def job(**payload):
    return SimpleNamespace(id="job-1", entity_id="ann-1", tenant_id="tenant-a", environment="BETA",
        issuer_ruc="20123456789", attempt_count=1, payload_json=payload)


def annulment():
    return SimpleNamespace(id="ann-1", tenant_id="tenant-a", environment="BETA", issuer_ruc="20123456789",
        ticket="T-1", xml_hash="a" * 64, tax_status="PENDING", transport_status="SENT", cdr_zip_base64=None, cdr_hash=None,
        cdr_code=None, cdr_description=None, cdr_observations_json=None)


def test_executor_rejects_ticket_or_hash_mismatch_without_consulting(monkeypatch):
    called = False
    def consult(item):
        nonlocal called; called = True
    monkeypatch.setattr("plugins.fiscal_annulments.backend.services.annulments.consult_ticket", consult)
    outcome = executor._execute_annulment(Db(annulment()), job(annulment_id="ann-1", expected_ticket="OTHER", expected_xml_hash="a" * 64))
    assert outcome.outcome == "manual_review" and not called


def test_executor_consults_ticket_only_and_accepts_conclusive_cdr(monkeypatch):
    monkeypatch.setattr("plugins.fiscal_annulments.backend.services.annulments.consult_ticket",
                        lambda item: {"code": "0", "cdr_zip_base64": "Y2Ry", "observations": []})
    outcome = executor._execute_annulment(Db(annulment()), job(annulment_id="ann-1", expected_ticket="T-1", expected_xml_hash="a" * 64))
    assert outcome.outcome == "completed"
