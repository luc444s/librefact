from __future__ import annotations

import base64


def despatch_request(**overrides) -> dict:
    request = {
        "environment": "BETA",
        "document_type": "09",
        "series": "T001",
        "issue_date": "2026-12-02",
        "issuer_name": "EMISOR PRUEBA SAC",
        "recipient": {
            "doc_type": "6",
            "doc_number": "20987654321",
            "name": "DESTINATARIO PRUEBA SAC",
        },
        "shipment": {
            "transfer_code": "01",
            "transfer_mode": "02",
            "transfer_date": "2026-12-02",
            "weight_total": 1.0,
            "weight_unit": "KGM",
            "departure": {"ubigeo": "150101", "address": "PARTIDA PRUEBA"},
            "arrival": {"ubigeo": "150122", "address": "LLEGADA PRUEBA"},
        },
        "items": [
            {"code": "P001", "description": "BIEN DE PRUEBA", "quantity": 1, "unit": "NIU"}
        ],
    }
    request.update(overrides)
    return request


def despatch31_request(**overrides) -> dict:
    request = despatch_request(
        document_type="31",
        series="V001",
        issuer_name="TRANSPORTISTA PRUEBA SAC",
        sender={
            "doc_type": "6",
            "doc_number": "20111111111",
            "name": "REMITENTE PRUEBA SAC",
        },
        vehicle={"plate": "ABC123", "circulation": "TUC1234567890"},
        driver={
            "doc_type": "1",
            "doc_number": "12345678",
            "first_name": "JUAN",
            "family_name": "PEREZ",
            "license": "Q12345678",
        },
    )
    request["shipment"] = {
        **request["shipment"],
        "description": "VENTA",
        "packages": 2,
        "indicators": ["SUNAT_Envio_IndicadorRetornoVehiculoVacio"],
    }
    request["items"] = [
        {
            "code": "BIEN-1",
            "description": "BIEN DE PRUEBA",
            "quantity": 2,
            "unit": "NIU",
            "tariff_code": "1234567890",
            "normalized_good": True,
        }
    ]
    request.update(overrides)
    return request


def emit_result(ticket: str = "TICKET-SINTETICO-001") -> dict:
    return {
        "success": True,
        "provider": "PE_SUNAT_GREENTER",
        "transport_status": "SENT",
        "tax_status": "PENDING",
        "ticket": ticket,
        "xml_base64": base64.b64encode(b"<DespatchAdvice/>").decode(),
        "xml_hash": "xml-synthetic-hash",
        "zip_base64": base64.b64encode(b"PK-SYNTHETIC-ZIP").decode(),
        "zip_hash": "zip-synthetic-hash",
        "errors": [],
    }


def status_result(code: str = "0", observations: list[str] | None = None) -> dict:
    return {
        "success": code == "0",
        "provider": "PE_SUNAT_GREENTER",
        "transport_status": "DELIVERED" if code in ("0", "99") else "SENT",
        "tax_status": "ACCEPTED" if code == "0" else "PENDING",
        "code": code,
        "description": "PROCESO SINTETICO",
        "observations": observations or [],
        "cdr_zip_base64": base64.b64encode(b"PK-SYNTHETIC-CDR").decode() if code == "0" else None,
        "cdr_hash": "cdr-synthetic-hash" if code == "0" else None,
        "errors": [],
    }
