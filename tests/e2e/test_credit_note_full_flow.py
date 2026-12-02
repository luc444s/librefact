from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.tests.credit_note_helpers import note, accepted_result

def test_local_artifact_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ROOT", tmp_path)
    value = note(); service._apply_result(value, accepted_result())
    filename, mime, content = service.artifact(value, "pdf")
    assert filename.endswith(".pdf") and mime == "application/pdf" and content.startswith(b"%PDF")
