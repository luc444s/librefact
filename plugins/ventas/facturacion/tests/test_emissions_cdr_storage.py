from __future__ import annotations

import base64
import json
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plugins.ventas.facturacion.backend.services import emissions


CDR_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<ApplicationResponse xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ReferenceID>F001-3</cbc:ReferenceID>
  <cac:DocumentResponse><cac:Response>
    <cbc:ResponseCode>0</cbc:ResponseCode>
    <cbc:Description>La Factura numero F001-3, ha sido aceptada</cbc:Description>
  </cac:Response></cac:DocumentResponse>
  <cbc:Note>4093 - El codigo de ubigeo del domicilio fiscal del emisor no es valido</cbc:Note>
</ApplicationResponse>
"""


def _cdr_zip_base64() -> str:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("R-10180103126-01-F001-3.xml", CDR_XML)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class CdrStorageTest(unittest.TestCase):
    def test_parse_cdr_zip_accepts_response_zero_with_observations(self) -> None:
        parsed = emissions._parse_cdr_zip(base64.b64decode(_cdr_zip_base64()))

        self.assertTrue(parsed["accepted"])
        self.assertEqual(parsed["response_code"], "0")
        self.assertEqual(parsed["reference_id"], "F001-3")
        self.assertEqual(parsed["observations"][0]["code"], "4093")
        self.assertEqual(parsed["observations"][0]["field"], "RegistrationAddress/ID")

    def test_apply_adapter_result_stores_zip_and_keeps_accepted_status(self) -> None:
        payload = {
            "document": {"type": "invoice", "serie": "F001", "number": 3},
            "issuer": {"ruc": "10180103126"},
        }
        result = {
            "success": True,
            "status": "accepted",
            "xml_filename": "10180103126-01-F001-3",
            "xml_signed_hash": "a" * 64,
            "cdr_zip_base64": _cdr_zip_base64(),
        }
        emission = SimpleNamespace()

        with patch.object(emissions, "_PROJECT_ROOT", self._temp_project_root()):
            emissions._apply_adapter_result(emission, payload, result)

        self.assertEqual(emission.status, "ACCEPTED")
        self.assertEqual(emission.cdr_response_code, "0")
        self.assertEqual(emission.cdr_zip_path, "storage/sunat/cdr/10180103126/01/F001-3/10180103126-01-F001-3.zip")
        self.assertEqual(emission.cdr_zip_size, len(base64.b64decode(result["cdr_zip_base64"])))
        observations = json.loads(emission.cdr_observations_json)
        self.assertEqual(observations[0]["code"], "4093")

    def _temp_project_root(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        return Path(temp_dir.name)


if __name__ == "__main__":
    unittest.main()
