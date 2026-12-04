import base64, hashlib
from types import SimpleNamespace
def note(**changes):
    values=dict(issuer_ruc="20123456789",series="FD01",number=1,total=118.0,currency="PEN",attempt_count=0,transport_status="SENDING",tax_status="PENDING",cdr_code=None,xml_path=None,xml_hash=None,pdf_path=None,pdf_hash=None,cdr_path=None,cdr_hash=None,response_json=None,snapshot_json='{}',environment="BETA",document_type="08")
    values.update(changes); return SimpleNamespace(**values)
def accepted_result(notes=None):
    enc=lambda value:base64.b64encode(value).decode(); xml=b"<signed-debit-note/>"
    result={"success":True,"status":"accepted","cdr_code":"0","xml_signed_hash":hashlib.sha256(xml).hexdigest(),"xml_base64":enc(xml),"cdr_zip_base64":enc(b"PK\x03\x04cdr")}
    if notes is not None: result["cdr_notes"]=notes
    return result
