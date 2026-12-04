import base64
import hashlib
from types import SimpleNamespace
from plugins.ventas.facturacion.backend.credit_notes import service

def note(**changes):
    values = dict(issuer_ruc="20123456789", series="FC01", number=1, total=118.0,
                  currency="PEN", attempt_count=0, transport_status="SENDING",
                  tax_status="PENDING", cdr_code=None, xml_path=None, xml_hash=None,
                  pdf_path=None, pdf_hash=None, cdr_path=None, cdr_hash=None,
                  response_json=None, snapshot_json='{"issuer":{"ruc":"20123456789"}}',
                  environment="BETA", document_type="07")
    values.update(changes)
    return SimpleNamespace(**values)

def accepted_result(notes=None):
    encode = lambda value: base64.b64encode(value).decode()
    result = {"success": True, "status": "accepted", "cdr_code": "0",
              "xml_signed_hash": hashlib.sha256(b"<signed-credit-note/>").hexdigest(),
              "xml_base64": encode(b"<signed-credit-note/>"),
              "cdr_zip_base64": encode(b"PK\x03\x04cdr")}
    if notes is not None:
        result["cdr_notes"] = notes
    return result
