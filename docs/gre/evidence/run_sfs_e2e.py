#!/usr/bin/env python3
"""Exercise a positive and negative GRE Transportista through SFS 2.6."""

import argparse
import base64
import hashlib
import json
import time
import urllib.request
import uuid
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "fixtures/gre31-max.xml"
EVIDENCE = ROOT / "sfs-e2e-evidence.json"
BASE = "http://127.0.0.1:9000"
ISSUER_RUC = "20123456789"
NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
EXTENSIONS = "{urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2}UBLExtensions"
EXTENSION = "{urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2}UBLExtension"

for prefix, uri in {
    "": "urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}.items():
    ET.register_namespace(prefix, uri)


def request(path, body=None, content_type="application/json; charset=utf-8"):
    data = None if body is None else body.encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": content_type})
    with urllib.request.urlopen(req, timeout=15) as response:
        return response.read()


def make_xml(number, negative):
    root = ET.fromstring(FIXTURE.read_bytes())
    # Greenter's unsigned fixture reserves an empty signature extension. SFS
    # appends its own signed UBLExtension instead of filling that placeholder,
    # which would leave the original empty extension invalid against UBL XSD.
    extensions = root.find(EXTENSIONS)
    if extensions is not None:
        for extension in list(extensions.findall(EXTENSION)):
            extensions.remove(extension)
    signature = root.find("cac:Signature", NS)
    if signature is not None:
        signature_id = signature.find("cbc:ID", NS)
        if signature_id is not None:
            signature.remove(signature_id)
    for line in list(root.findall("cac:DespatchLine", NS)):
        line_id = line.find("cbc:ID", NS)
        if line_id is not None and line_id.text == "0":
            root.remove(line)
            continue
        item = line.find("cac:Item", NS)
        if item is not None:
            for classification in list(item.findall("cac:CommodityClassification", NS)):
                item.remove(classification)
            for optional_tag in ("cac:StandardItemIdentification", "cac:AdditionalItemProperty"):
                for optional_node in list(item.findall(optional_tag, NS)):
                    item.remove(optional_node)
    root.find("cbc:ID", NS).text = number
    root.find("cbc:IssueDate", NS).text = datetime.now(timezone.utc).date().isoformat()
    if negative:
        # The filename declares 31, while the payload deliberately violates it.
        root.find("cbc:DespatchAdviceTypeCode", NS).text = "99"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def archive(name, xml):
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as output:
        output.writestr(name + ".xml", xml)
    return stream.getvalue()


def import_soap(filename, payload):
    encoded = base64.b64encode(payload).decode("ascii")
    envelope = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:sfs="http://gencdp.soap.facturador.sistema/"><soap:Body>'
        '<sfs:generarComprobante><arg0>%s</arg0><arg1>%s</arg1>'
        '</sfs:generarComprobante></soap:Body></soap:Envelope>' % (filename, encoded)
    )
    response = request("/soap/TransferirArchivoSoap", envelope, "text/xml; charset=utf-8")
    root = ET.fromstring(response)
    fault = root.find(".//{http://schemas.xmlsoap.org/soap/envelope/}Fault")
    if fault is not None:
        raise RuntimeError("SFS SOAP fault: " + " ".join(fault.itertext()))


def post_api(operation, payload):
    raw = request("/api/%s.htm" % operation, json.dumps(payload))
    return json.loads(raw.decode("utf-8"))


def find_row(number):
    result = post_api("ActualizarPantalla", {"txtSecuencia": "000"})
    for row in result.get("listaBandejaFacturador") or []:
        if row.get("tip_docu") == "31" and row.get("num_docu") == number:
            return row
    return None


def run_case(number, negative):
    xml = make_xml(number, negative)
    name = ISSUER_RUC + "-31-" + number
    payload = archive(name, xml)
    started = datetime.now(timezone.utc).isoformat()
    import_soap(name + ".zip", payload)
    row = None
    for _ in range(30):
        row = find_row(number)
        if row:
            break
        time.sleep(0.5)
    if not row:
        raise RuntimeError("SFS did not import " + name)

    # SOAP imports XML as 07 (por validar). Processing is an explicit second
    # step in SFS; HTTP 200/import alone is not acceptance.
    post_api(
        "GenerarComprobante",
        {"num_ruc": ISSUER_RUC, "tip_docu": "31", "num_docu": number},
    )
    for _ in range(60):
        row = find_row(number)
        if row and row.get("ind_situ") not in ("01", "07"):
            break
        time.sleep(0.5)
    return {
        "case": "negative" if negative else "positive",
        "identity": name,
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "input_xml_sha256": hashlib.sha256(xml).hexdigest(),
        "input_zip_sha256": hashlib.sha256(payload).hexdigest(),
        "expected": "06" if negative else "02",
        "status": row.get("ind_situ") if row else None,
        "message": row.get("des_obse") if row else None,
        "artifact": row.get("nom_arch") if row else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sfs-dir", required=True, type=Path)
    args = parser.parse_args()
    jar = args.sfs_dir / "facturadorApp-2.6.jar"
    if not jar.is_file():
        raise SystemExit("SFS 2.6 JAR not found")
    token = uuid.uuid4().hex[:7].upper()
    # V001 is the configured test series; only the correlativo is randomized.
    cases = [run_case("V001-%d" % (int(token, 16) % 800000 + 100000), False)]
    positive_number = cases[0]["identity"].split("-31-", 1)[1]
    series, correlativo = positive_number.split("-")
    cases.append(run_case("%s-%d" % (series, int(correlativo) + 1), True))
    evidence = {
        "schema_version": 1,
        "sfs_version": "2.6",
        "endpoint": BASE + "/soap/TransferirArchivoSoap",
        "production_traffic": False,
        "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
        "cases": cases,
    }
    EVIDENCE.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n")
    print("wrote", EVIDENCE)
    if [case["status"] for case in cases] != ["02", "06"]:
        raise SystemExit("SFS did not reach positive=02 and negative=06")


if __name__ == "__main__":
    main()
