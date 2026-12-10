from __future__ import annotations

import os
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from plugins.ventas.facturacion.backend.services import sales_mapper


class IssuerDatabase:
    def scalar(self, _statement):
        return SimpleNamespace(
            ruc="10180103126",
            subject="/C=PE/O=ARMAS QUEZADA TITO MILTON/OU=10180103126",
        )


class SalesMapperIssuerAddressTest(unittest.TestCase):
    def test_issuer_address_uses_structured_sunat_env(self) -> None:
        env = {
            "LIBREFACT_SUNAT_RUC": "10180103126",
            "LIBREFACT_SUNAT_ISSUER_LEGAL_NAME": "ARMAS QUEZADA TITO MILTON",
            "LIBREFACT_SUNAT_ISSUER_UBIGEO": "130101",
            "LIBREFACT_SUNAT_ISSUER_DIRECCION": "TRUJILLO",
            "LIBREFACT_SUNAT_ISSUER_DEPARTAMENTO": "La Libertad",
            "LIBREFACT_SUNAT_ISSUER_PROVINCIA": "Trujillo",
            "LIBREFACT_SUNAT_ISSUER_DISTRITO": "Trujillo",
            "LIBREFACT_SUNAT_ISSUER_PAIS": "PE",
        }
        order = SimpleNamespace(
            tenant_id="tenant-1",
            document_type="FACTURA",
            customer_document_number="20000000001",
            customer_name="CLIENTE SAC",
            customer_address="AV CLIENTE",
            document_series="F001",
            document_number=3,
            order_date=date(2026, 9, 20),
            items=[_item(description="Servicio", unit_price=118, unit_value=100, tax_amount=18, line_total=118)],
        )

        with patch.dict(os.environ, env, clear=True):
            payload = sales_mapper.map_order_to_adapter_payload(IssuerDatabase(), order=order)

        address = payload["issuer"]["address"]
        self.assertEqual(address["ubigueo"], "130101")
        self.assertEqual(address["cod_local"], "0000")
        self.assertEqual(address["direccion"], "TRUJILLO")
        self.assertEqual(address["departamento"], "La Libertad")
        self.assertEqual(address["provincia"], "Trujillo")
        self.assertEqual(address["distrito"], "Trujillo")
        self.assertEqual(address["codigo_pais"], "PE")
        self.assertNotEqual(address["direccion"], "Sin direccion")

    def test_item_fiscal_codes_are_propagated_to_adapter_payload(self) -> None:
        env = {
            "LIBREFACT_SUNAT_RUC": "10180103126",
            "LIBREFACT_SUNAT_ISSUER_LEGAL_NAME": "ARMAS QUEZADA TITO MILTON",
        }
        order = SimpleNamespace(
            tenant_id="tenant-1",
            document_type="FACTURA",
            customer_document_number="20000000001",
            customer_name="CLIENTE SAC",
            customer_address="AV CLIENTE",
            document_series="F001",
            document_number=4,
            order_date=date(2026, 9, 21),
            items=[_item(
                description="gaseosa pepsi 500ml",
                product_code="7750670014984",
                sunat_product_code="50202306",
                sunat_product_scheme="UNSPSC",
                unit_code="NIU",
                unit_scheme="SUNAT_03",
                unit_price=3.0,
                unit_value=2.54,
                tax_amount=0.46,
                line_total=3.0,
            )],
        )

        with patch.dict(os.environ, env, clear=True):
            payload = sales_mapper.map_order_to_adapter_payload(IssuerDatabase(), order=order)

        self.assertEqual(payload["items"][0]["description"], "gaseosa pepsi 500ml")
        self.assertEqual(payload["items"][0]["sku"], "7750670014984")
        self.assertEqual(payload["items"][0]["product_code"], "50202306")
        self.assertEqual(payload["items"][0]["product_scheme"], "UNSPSC")
        self.assertEqual(payload["items"][0]["unit_code"], "NIU")
        self.assertEqual(payload["items"][0]["unit_scheme"], "SUNAT_03")


class CatalogIndependentItemTest(unittest.TestCase):
    def test_mapper_uses_snapshot_without_database_queries(self) -> None:
        class NoDatabaseAccess:
            def scalar(self, _statement):
                return SimpleNamespace(
                    ruc="10180103126",
                    subject="/C=PE/O=ARMAS QUEZADA TITO MILTON/OU=10180103126",
                )

            def execute(self, *_args, **_kwargs):
                raise AssertionError("El mapper tributario no debe consultar el catálogo")

        order = SimpleNamespace(
            tenant_id="tenant-1",
            document_type="BOLETA",
            customer_document_number="12345678",
            customer_name="CLIENTE",
            customer_address="",
            document_series="B001",
            document_number=1,
            order_date=date(2026, 12, 1),
            items=[_item(description="Servicio sin catálogo", product_id=None)],
        )
        env = {"LIBREFACT_SUNAT_RUC": "10180103126"}
        with patch.dict(os.environ, env, clear=True):
            payload = sales_mapper.map_order_to_adapter_payload(NoDatabaseAccess(), order=order)
        self.assertEqual(payload["items"][0]["description"], "Servicio sin catálogo")


def _item(**overrides):
    values = {
        "product_id": None,
        "product_code": None,
        "sunat_product_code": None,
        "sunat_product_scheme": None,
        "description": "Item",
        "unit_code": "NIU",
        "unit_scheme": "SUNAT_03",
        "quantity": 1,
        "unit_value": 10,
        "unit_price": 11.8,
        "discount_amount": 0,
        "tax_affectation_code": "10",
        "subtotal": 10,
        "tax_amount": 1.8,
        "line_total": 11.8,
        "tax_rate": 18,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


if __name__ == "__main__":
    unittest.main()
