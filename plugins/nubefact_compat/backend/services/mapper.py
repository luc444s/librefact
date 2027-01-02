from __future__ import annotations

import os
from decimal import Decimal

from .contract import ContractError, as_decimal, normalize_customer_document
from .dates import parse_date

DOC_TYPES = {1: "invoice", 2: "boleta", 3: "credit_note", 4: "debit_note"}
CUSTOMER_TYPES = {0: "0", 1: "1", 6: "6"}
TAX_CODES = {1: "10", 2: "20", 3: "30", 4: "40", 5: "11", 6: "12", 7: "13", 8: "14", 9: "15", 10: "16", 11: "17", 12: "21", 13: "31", 14: "32", 15: "33", 16: "34", 17: "35", 18: "36", 19: "37", 20: "00"}
GRE_INDICATORS = {
    "01": "SUNAT_Envio_IndicadorPagadorFlete_Remitente",
    "02": "SUNAT_Envio_IndicadorPagadorFlete_Subcontratador",
    "03": "SUNAT_Envio_IndicadorPagadorFlete_Tercero",
    "04": "SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio",
    "05": "SUNAT_Envio_IndicadorRetornoVehiculoVacio",
    "06": "SUNAT_Envio_IndicadorTrasporteSubcontratado",
    "07": "SUNAT_Envio_IndicadorVehiculoConductoresTransp",
}


def _number(value, name: str, default=0.0) -> float:
    if value in (None, ""):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{name} debe ser numérico") from exc


def _adapter_number(value, name: str, default: str = "0") -> Decimal:
    if value in (None, ""):
        return Decimal(default)
    return as_decimal(value, field=name)


def to_adapter(data: dict, issuer_ruc: str) -> dict:
    kind = data["tipo_de_comprobante"]
    if kind not in DOC_TYPES:
        raise ContractError("El comprobante no es factura, boleta o nota")
    customer_type = CUSTOMER_TYPES.get(int(data.get("cliente_tipo_de_documento", 0)))
    if customer_type is None:
        raise ContractError("Tipo de documento del cliente no soportado por SUNAT")
    tax_rate = _adapter_number(data.get("porcentaje_de_igv"), "porcentaje_de_igv", "18")
    items = []
    for index, item in enumerate(data.get("items") or []):
        if not isinstance(item, dict):
            raise ContractError(f"items[{index}] debe ser un objeto")
        try:
            affectation = TAX_CODES.get(int(item.get("tipo_de_igv", 1)), "10")
        except (TypeError, ValueError):
            affectation = "10"
        items.append({
            "description": str(item.get("descripcion") or ""),
            "quantity": _adapter_number(item.get("cantidad"), "cantidad"),
            "unit_value": _adapter_number(item.get("valor_unitario"), "valor_unitario"),
            "discount": _adapter_number(item.get("descuento"), "descuento"),
            "subtotal": _adapter_number(item.get("subtotal"), "subtotal"),
            "igv": _adapter_number(item.get("igv"), "igv"),
            "tax_rate": tax_rate,
            "tax_affectation_code": affectation,
            "total": _adapter_number(item.get("total"), "total"),
            "unit_code": str(item.get("unidad_de_medida") or "NIU"),
            "sku": str(item.get("codigo") or ""),
            **({"product_code": str(item["codigo_producto_sunat"])} if item.get("codigo_producto_sunat") else {}),
        })
    if not items:
        raise ContractError("items debe contener al menos un elemento")
    payload = {
        "tax_authority": {"country": "PE", "code": "SUNAT", "provider": "greenter"},
        "document": {"type": DOC_TYPES[kind], "serie": data["serie"], "number": data["numero"],
                     "currency": "PEN" if int(data.get("moneda", 1)) == 1 else "USD",
                     "issue_date": parse_date(data["fecha_de_emision"]).isoformat()},
        "issuer": {"ruc": issuer_ruc, "legal_name": os.getenv("LIBREFACT_SUNAT_ISSUER_LEGAL_NAME", "LIBREFACT BETA TEST"),
                   "address": {"cod_local": os.getenv("LIBREFACT_SUNAT_ISSUER_COD_LOCAL", "0000"),
                               "direccion": os.getenv("LIBREFACT_SUNAT_ISSUER_DIRECCION", "Sin direccion"), "codigo_pais": "PE"}},
        "customer": {"document_type": customer_type, "document_number": normalize_customer_document(data, kind),
                     "legal_name": str(data.get("cliente_denominacion") or ""), "address": str(data.get("cliente_direccion") or "")},
        "items": items,
        "totals": {"taxable": _adapter_number(data.get("total_gravada"), "total_gravada"),
                   "igv": _adapter_number(data.get("total_igv"), "total_igv"), "total": _adapter_number(data.get("total"), "total")},
    }
    if kind in (3, 4):
        affected = str(data.get("documento_que_se_modifica_tipo") or "").zfill(2)
        payload["reference"] = {"document_type": affected, "serie": str(data.get("documento_que_se_modifica_serie") or ""),
                                "number": int(data.get("documento_que_se_modifica_numero") or 0),
                                "reason_code": str(data.get("tipo_de_nota_de_credito") or data.get("tipo_de_nota_de_debito") or "01"),
                                "reason": str(data.get("observaciones") or "CORRECCION")}
    return payload


def apply_declared_amounts(payload: dict, data: dict) -> dict:
    """Overlay externally declared amounts onto an adapter payload verbatim."""
    result = dict(payload)
    declared_items = data.get("items") or []
    items = []
    for index, mapped in enumerate(payload.get("items") or []):
        item = dict(mapped)
        source = declared_items[index] if index < len(declared_items) and isinstance(declared_items[index], dict) else None
        if source is not None:
            for source_key, target_key in (
                ("cantidad", "quantity"),
                ("valor_unitario", "unit_value"),
                ("descuento", "discount"),
                ("subtotal", "subtotal"),
                ("igv", "igv"),
                ("total", "total"),
            ):
                if source.get(source_key) not in (None, ""):
                    item[target_key] = _adapter_number(source.get(source_key), source_key)
        items.append(item)
    result["items"] = items
    totals = dict(payload.get("totals") or {})
    for source_key, target_key in (
        ("total_gravada", "taxable"),
        ("total_igv", "igv"),
        ("total", "total"),
    ):
        if data.get(source_key) not in (None, ""):
            totals[target_key] = _adapter_number(data.get(source_key), source_key)
    result["totals"] = totals
    customer = dict(payload.get("customer") or {})
    if data.get("cliente_numero_de_documento") not in (None, ""):
        customer["document_number"] = normalize_customer_document(data, int(data.get("tipo_de_comprobante") or 0))
    result["customer"] = customer
    return result


def _date(value: object, name: str) -> str:
    try:
        return parse_date(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{name} debe tener formato DD-MM-YYYY") from exc


def _party(data: dict, prefix: str) -> dict:
    return {"doc_type": str(data.get(f"{prefix}_documento_tipo") or ""),
            "doc_number": str(data.get(f"{prefix}_documento_numero") or ""),
            "name": str(data.get(f"{prefix}_denominacion") or "")}


def to_gre(data: dict, issuer_ruc: str, environment: str) -> dict:
    """Translate the Nubefact GRE 1.8 vocabulary without rebuilding UBL rules."""
    kind = int(data["tipo_de_comprobante"])
    if kind not in (7, 8):
        raise ContractError("La guía debe ser tipo 7 u 8")
    transportista = kind == 8
    customer = {"doc_type": str(data.get("cliente_tipo_de_documento") or ""),
                "doc_number": str(data.get("cliente_numero_de_documento") or ""),
                "name": str(data.get("cliente_denominacion") or "")}
    recipient = _party(data, "destinatario") if transportista else customer
    indicator = str(data.get("sunat_envio_indicador") or "")
    indicators = [GRE_INDICATORS[indicator]] if indicator in GRE_INDICATORS else []
    # In the remitente manual code 06 means M1/L; transportista uses subcontracting.
    if not transportista and indicator == "06":
        indicators = ["SUNAT_Envio_IndicadorTrasladoVehiculoM1L"]
    shipment = {
        "transfer_code": str(data.get("motivo_de_traslado") or "13"),
        "transfer_mode": str(data.get("tipo_de_transporte") or "01"),
        "transfer_date": _date(data.get("fecha_de_inicio_de_traslado"), "fecha_de_inicio_de_traslado"),
        "weight_total": _number(data.get("peso_bruto_total"), "peso_bruto_total"),
        "weight_unit": str(data.get("peso_bruto_unidad_de_medida") or "KGM"),
        "packages": int(_number(data.get("numero_de_bultos"), "numero_de_bultos")),
        "departure": {"ubigeo": str(data.get("punto_de_partida_ubigeo") or ""), "address": str(data.get("punto_de_partida_direccion") or ""), "establishment_code": str(data.get("punto_de_partida_codigo_establecimiento_sunat") or "")},
        "arrival": {"ubigeo": str(data.get("punto_de_llegada_ubigeo") or ""), "address": str(data.get("punto_de_llegada_direccion") or ""), "establishment_code": str(data.get("punto_de_llegada_codigo_establecimiento_sunat") or "")},
        "indicators": indicators,
    }
    if data.get("fecha_de_entrega_al_transportista"):
        shipment["delivery_date"] = _date(data["fecha_de_entrega_al_transportista"], "fecha_de_entrega_al_transportista")
    if data.get("motivo_de_traslado_otros_descripcion"):
        shipment["transfer_description"] = str(data["motivo_de_traslado_otros_descripcion"])
    items = [{"unit_code": str(x.get("unidad_de_medida") or "NIU"), "sku": str(x.get("codigo") or ""),
              "description": str(x.get("descripcion") or ""), "quantity": _number(x.get("cantidad"), "cantidad"),
              **({"customs_code": str(x["codigo_dam"])} if x.get("codigo_dam") else {}),
              **({"tariff_code": str(x["partida_arancelaria"]), "normalized_good": True} if x.get("partida_arancelaria") else {})}
             for x in data.get("items") or []]
    result = {"environment": environment, "issuer_name": os.getenv("LIBREFACT_SUNAT_ISSUER_LEGAL_NAME", "LIBREFACT BETA TEST"),
              "document_type": "31" if transportista else "09", "series": data["serie"],
              "issue_date": _date(data.get("fecha_de_emision"), "fecha_de_emision"), "recipient": recipient,
              "shipment": shipment, "items": items, "emit": True,
              "related_documents": [{"type": str(x.get("tipo") or "").zfill(2), "series": str(x.get("serie") or ""), "number": int(x.get("numero") or 0)} for x in data.get("documento_relacionado") or []]}
    if data.get("additional_documents_references"):
        result["related_documents"] += list(data["additional_documents_references"])
    if transportista:
        result["sender"] = customer
    carrier = _party(data, "transportista")
    if any(carrier.values()): result["carrier"] = carrier
    vehicle = {"plate": str(data.get("transportista_placa_numero") or ""), "tuc": str(data.get("tuc_vehiculo_principal") or ""),
               "authorization": str(data.get("numero_autorizacion_vehiculo_principal") or ""),
               "authority": str(data.get("entidad_emisora_vehiculo_principal") or data.get("entidad_emisora") or "")}
    result["vehicle"] = vehicle
    result["secondary_vehicles"] = [{"plate": str(x.get("placa_numero") or ""), "tuc": str(x.get("tuc") or ""),
                                      "authorization": str(x.get("numero_autorizacion") or ""), "authority": str(x.get("entidad_emisora") or "")} for x in data.get("vehiculos_secundarios") or []]
    driver = {"doc_type": str(data.get("conductor_documento_tipo") or ""), "doc_number": str(data.get("conductor_documento_numero") or ""),
              "first_name": str(data.get("conductor_nombre") or data.get("conductor_denominacion") or ""), "family_name": str(data.get("conductor_apellidos") or ""),
              "license": str(data.get("conductor_numero_licencia") or "")}
    if any(driver.values()): result["driver"] = driver
    result["secondary_drivers"] = [{"doc_type": str(x.get("documento_tipo") or ""), "doc_number": str(x.get("documento_numero") or ""),
                                     "first_name": str(x.get("nombre") or ""), "family_name": str(x.get("apellidos") or ""), "license": str(x.get("numero_licencia") or "")} for x in data.get("conductores_secundarios") or []]
    subcontractor = _party(data, "subcontratador")
    if any(subcontractor.values()): result["subcontractor"] = subcontractor
    payer = {"doc_type": str(data.get("pagador_servicio_documento_tipo_identidad") or ""), "doc_number": str(data.get("pagador_servicio_documento_numero_identidad") or ""), "name": str(data.get("pagador_servicio_denominacion") or "")}
    if any(payer.values()): result["payer"] = payer
    # v1.8 authority identifiers remain explicit in the immutable domain snapshot.
    for source, target in (("entidad_emisora_transportista", "carrier_authority"), ("mtc", "mtc_registration"), ("documento_relacionado_codigo", "customs_document_code")):
        if data.get(source): result[target] = str(data[source])
    if data.get("observaciones"): result["note"] = str(data["observaciones"])
    return result
