from __future__ import annotations

import os
import json
import base64
import unittest
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

from plugins.ventas.facturacion.backend.services import adapter_client


PROJECT_ROOT = Path(__file__).resolve().parents[4]


def _load_env() -> None:
    env_file = PROJECT_ROOT / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@unittest.skipUnless(
    os.environ.get("LIBREFACT_ALLOW_REAL_SUNAT_BETA_SEND") == "1",
    "Real SUNAT beta send is disabled. Set LIBREFACT_ALLOW_REAL_SUNAT_BETA_SEND=1 to run it.",
)
class AdapterClientSunatBetaTest(unittest.TestCase):
    def test_python_adapter_client_sends_invoice_with_env_issuer_address_to_sunat_beta(self) -> None:
        _load_env()

        self.assertEqual(os.environ.get("LIBREFACT_SUNAT_ENV"), "beta")
        self.assertIn("e-beta.sunat.gob.pe", os.environ.get("LIBREFACT_SUNAT_ENDPOINT", ""))

        ruc = self._required_env("LIBREFACT_SUNAT_RUC")
        serie = self._required_env("LIBREFACT_SUNAT_DOCUMENT_SERIE")
        correlative = int(self._required_env("LIBREFACT_SUNAT_DOCUMENT_CORRELATIVE"))

        payload = {
            "tax_authority": {
                "country": "PE",
                "code": "SUNAT",
                "provider": "greenter",
            },
            "document": {
                "type": "invoice",
                "serie": serie,
                "number": correlative,
                "currency": "PEN",
                "issue_date": date.today().isoformat(),
            },
            "issuer": {
                "ruc": ruc,
                "legal_name": os.environ.get("LIBREFACT_SUNAT_ISSUER_LEGAL_NAME", "LIBREFACT BETA TEST"),
                "address": self._issuer_address_from_env(),
            },
            "customer": {
                "document_type": os.environ.get("LIBREFACT_SUNAT_CUSTOMER_DOCUMENT_TYPE", "6"),
                "document_number": os.environ.get("LIBREFACT_SUNAT_CUSTOMER_DOCUMENT_NUMBER", "20000000001"),
                "legal_name": os.environ.get("LIBREFACT_SUNAT_CUSTOMER_LEGAL_NAME", "CLIENTE BETA SUNAT"),
            },
            "items": [
                {
                    "description": "Servicio beta Librefact con address env",
                    "quantity": 1,
                    "unit_value": 100,
                    "igv": 18,
                    "total": 118,
                }
            ],
            "totals": {
                "taxable": 100,
                "igv": 18,
                "total": 118,
            },
        }

        result = adapter_client.emit_document(payload)

        print("\nSUNAT beta response:")
        print(json.dumps({
            "success": result.get("success"),
            "status": result.get("status"),
            "provider": result.get("provider"),
            "document": result.get("document"),
            "xml_filename": result.get("xml_filename"),
            "xml_signed_hash": result.get("xml_signed_hash"),
            "cdr_zip_base64_present": bool(result.get("cdr_zip_base64")),
            "cdr_zip_base64_length": len(result.get("cdr_zip_base64") or ""),
            "cdr_code": result.get("cdr_code"),
            "cdr_description": result.get("cdr_description"),
            "cdr_notes": result.get("cdr_notes"),
            "sunat_code": result.get("sunat_code"),
            "sunat_description": result.get("sunat_description"),
            "errors": result.get("errors"),
        }, indent=2, ensure_ascii=False))

        self.assertEqual(result.get("provider"), "PE_SUNAT_GREENTER")
        self.assertIn(result.get("status"), {"accepted", "rejected"})
        self.assertTrue(result.get("xml_signed_hash"))
        self.assertTrue(result.get("cdr_zip_base64"))
        cdr_zip = base64.b64decode(result["cdr_zip_base64"], validate=True)
        with zipfile.ZipFile(BytesIO(cdr_zip)) as zf:
            self.assertTrue(any(Path(name).name.startswith("R-") and name.lower().endswith(".xml") for name in zf.namelist()))
        first_error = (result.get("errors") or [{}])[0]
        self.assertNotEqual(first_error.get("code"), "PIPELINE_ERROR")

        if result.get("status") == "accepted":
            address_observation_codes = {"4093", "4096", "4097", "4098"}
            notes = result.get("cdr_notes") or []
            remaining = [code for code in address_observation_codes if any(code in str(note) for note in notes)]
            self.assertEqual(remaining, [], f"Observaciones de domicilio fiscal siguen presentes: {remaining}")

    def _issuer_address_from_env(self) -> dict:
        return {
            "ubigueo": self._required_env("LIBREFACT_SUNAT_ISSUER_UBIGEO"),
            "cod_local": os.environ.get("LIBREFACT_SUNAT_ISSUER_COD_LOCAL", "0000") or "0000",
            "direccion": self._required_env("LIBREFACT_SUNAT_ISSUER_DIRECCION"),
            "departamento": self._required_env("LIBREFACT_SUNAT_ISSUER_DEPARTAMENTO"),
            "provincia": self._required_env("LIBREFACT_SUNAT_ISSUER_PROVINCIA"),
            "distrito": self._required_env("LIBREFACT_SUNAT_ISSUER_DISTRITO"),
            "codigo_pais": os.environ.get("LIBREFACT_SUNAT_ISSUER_PAIS", "PE") or "PE",
        }

    def _required_env(self, name: str) -> str:
        value = os.environ.get(name)
        self.assertTrue(value, f"{name} must be set")
        return value or ""
