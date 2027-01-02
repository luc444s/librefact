from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .dates import parse_date

OPERATIONS = {"generar_comprobante", "consultar_comprobante", "generar_anulacion", "consultar_anulacion", "generar_guia", "consultar_guia"}
GRE_OPERATIONS = {"generar_guia", "consultar_guia"}
TYPE_CODES = {1: "01", 2: "03", 3: "07", 4: "08", 7: "09", 8: "31"}
NUMERIC_FIELDS = {"numero", "cantidad", "valor_unitario", "precio_unitario", "descuento", "subtotal", "igv", "total", "total_gravada", "total_inafecta", "total_exonerada", "total_igv", "total_gratuita", "peso_bruto_total", "numero_de_bultos", "porcentaje_de_igv", "tipo_de_cambio", "total_descuento", "total_anticipo", "total_otros_cargos", "total_impuestos_bolsas"}
BOOLEAN_FIELDS = {"detraccion", "cancelado", "enviar_automaticamente_a_la_sunat", "enviar_automaticamente_al_cliente", "generado_por_contingencia", "anticipo_regularizacion"}
DATE_FIELDS = {"fecha_de_emision", "fecha_de_vencimiento", "fecha_de_inicio_de_traslado", "fecha_de_entrega_al_transportista", "fecha_de_pago"}
MONEY_QUANTUM = Decimal("0.01")
UNIT_VALUE_QUANTUM = Decimal("0.0001")


class ContractError(ValueError):
    pass


def as_decimal(value, *, field: str | None = None, error_type: type[ValueError] = ContractError) -> Decimal:
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, bool):
        raise error_type(f"{field or 'valor'} debe ser numérico")
    else:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise error_type(f"{field or 'valor'} debe ser numérico") from exc
    if not number.is_finite():
        raise error_type(f"{field or 'valor'} debe ser numérico")
    return number


def quantize_money(value) -> Decimal:
    return as_decimal(value).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def quantize_unit_value(value) -> Decimal:
    return as_decimal(value).quantize(UNIT_VALUE_QUANTUM, rounding=ROUND_HALF_UP)


def decimal_json_text(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("Decimal no finito no es serializable")
    text_value = format(value, "f")
    if "." in text_value:
        text_value = text_value.rstrip("0").rstrip(".")
    if text_value in ("", "-0"):
        text_value = "0"
    return text_value


def _encode_json(value, *, sort_keys: bool, separators: tuple[str, str], ensure_ascii: bool) -> str:
    item_separator, key_separator = separators
    if isinstance(value, Decimal):
        return decimal_json_text(value)
    if isinstance(value, dict):
        entries = value.items()
        if sort_keys:
            entries = sorted(entries, key=lambda entry: str(entry[0]))
        return "{" + item_separator.join(
            _encode_json(str(key), sort_keys=sort_keys, separators=separators, ensure_ascii=ensure_ascii)
            + key_separator
            + _encode_json(item, sort_keys=sort_keys, separators=separators, ensure_ascii=ensure_ascii)
            for key, item in entries
        ) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + item_separator.join(
            _encode_json(item, sort_keys=sort_keys, separators=separators, ensure_ascii=ensure_ascii)
            for item in value
        ) + "]"
    return json.dumps(value, ensure_ascii=ensure_ascii, separators=separators, sort_keys=sort_keys)


def dumps(value, *, sort_keys: bool = False, separators: tuple[str, str] | None = None, ensure_ascii: bool = False) -> str:
    """Serialize JSON preserving Decimal values as JSON numbers (never strings)."""
    if separators is None:
        separators = (", ", ": ")
    return _encode_json(value, sort_keys=sort_keys, separators=separators, ensure_ascii=ensure_ascii)


def _is_boleta_document(data: dict, kind: int) -> bool:
    if kind == 2:
        return True
    if kind not in (3, 4):
        return False
    affected = data.get("documento_que_se_modifica_tipo")
    try:
        return int(affected) in (2, 3)
    except (TypeError, ValueError):
        return False


def normalize_customer_document(data: dict, kind: int | None = None) -> str:
    """Return the canonical customer document number for boletas/notes."""
    raw = str(data.get("cliente_numero_de_documento") or "")
    if kind is None:
        try:
            kind = int(data.get("tipo_de_comprobante"))
        except (TypeError, ValueError):
            return raw
    if not _is_boleta_document(data, kind):
        return raw
    try:
        document_type = int(data.get("cliente_tipo_de_documento"))
    except (TypeError, ValueError):
        return raw
    if document_type != 1:
        return raw
    candidate = raw.strip().upper()
    if candidate in ("VARIOS", "00000000"):
        return "00000000"
    return raw


def _normalize(key: str, value):
    if isinstance(value, dict):
        return {k: _normalize(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(key, item) for item in value]
    if key in BOOLEAN_FIELDS and isinstance(value, str):
        if value.lower() in ("true", "false"):
            return value.lower() == "true"
        raise ContractError(f"{key} debe ser booleano")
    if key in NUMERIC_FIELDS:
        if isinstance(value, str):
            if value == "":
                return value
            try:
                return Decimal(value)
            except InvalidOperation as exc:
                raise ContractError(f"{key} debe ser numérico") from exc
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return as_decimal(value, field=key)
    if key in DATE_FIELDS and value not in (None, ""):
        try:
            return parse_date(value).strftime("%d-%m-%Y")
        except (TypeError, ValueError) as exc:
            raise ContractError(f"{key} debe tener formato DD-MM-YYYY") from exc
    return value


def _strict_normalize(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ContractError("El cuerpo JSON debe ser un objeto")
    data = {key: _normalize(key, value) for key, value in payload.items()}
    operation = data.get("operacion")
    if operation not in OPERATIONS:
        raise ContractError("operacion no soportada")
    try:
        kind = int(data["tipo_de_comprobante"])
        data["tipo_de_comprobante"] = kind
        data["numero"] = int(data["numero"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractError("tipo_de_comprobante y numero son obligatorios") from exc
    if kind not in TYPE_CODES:
        raise ContractError("tipo_de_comprobante no soportado")
    if operation in GRE_OPERATIONS and kind not in (7, 8):
        raise ContractError(f"{operation} requiere tipo 7 u 8")
    if operation not in GRE_OPERATIONS and kind in (7, 8):
        raise ContractError("La operación no admite guías")
    series = str(data.get("serie") or "")
    if len(series) != 4:
        raise ContractError("serie debe tener cuatro caracteres")
    data["serie"] = series.upper()
    if "cliente_numero_de_documento" in data:
        data["cliente_numero_de_documento"] = normalize_customer_document(data, kind)
    if operation == "generar_comprobante":
        for required in ("fecha_de_emision", "cliente_tipo_de_documento", "cliente_numero_de_documento", "cliente_denominacion", "items"):
            if data.get(required) in (None, "", []):
                raise ContractError(f"{required} es obligatorio")
        if kind == 1 and (int(data["cliente_tipo_de_documento"]) != 6 or len(str(data["cliente_numero_de_documento"])) != 11):
            raise ContractError("La factura requiere RUC de cliente de 11 dígitos")
    if operation in GRE_OPERATIONS:
        expected = "T" if kind == 7 else "V"
        if not data["serie"].startswith(expected):
            raise ContractError(f"La guía tipo {kind} requiere serie {expected}***")
    if operation == "generar_guia":
        required = ("fecha_de_emision", "cliente_tipo_de_documento", "cliente_numero_de_documento",
                    "cliente_denominacion", "peso_bruto_total", "peso_bruto_unidad_de_medida",
                    "fecha_de_inicio_de_traslado", "transportista_placa_numero",
                    "punto_de_partida_ubigeo", "punto_de_partida_direccion",
                    "punto_de_llegada_ubigeo", "punto_de_llegada_direccion", "items")
        for field in required:
            if data.get(field) in (None, "", []):
                raise ContractError(f"{field} es obligatorio")
        if kind == 7:
            for field in ("motivo_de_traslado", "numero_de_bultos", "tipo_de_transporte"):
                if data.get(field) in (None, ""):
                    raise ContractError(f"{field} es obligatorio para GRE Remitente")
            mode = str(data["tipo_de_transporte"])
            conditional = (("transportista_documento_tipo", "transportista_documento_numero", "transportista_denominacion", "fecha_de_entrega_al_transportista")
                           if mode == "01" else ("conductor_documento_tipo", "conductor_documento_numero", "conductor_nombre", "conductor_apellidos", "conductor_numero_licencia"))
            for field in conditional:
                if data.get(field) in (None, ""):
                    raise ContractError(f"{field} es obligatorio para el tipo de transporte")
        else:
            for field in ("destinatario_documento_tipo", "destinatario_documento_numero", "destinatario_denominacion",
                          "conductor_documento_tipo", "conductor_documento_numero", "conductor_nombre", "conductor_apellidos", "conductor_numero_licencia"):
                if data.get(field) in (None, ""):
                    raise ContractError(f"{field} es obligatorio para GRE Transportista")
        if len(data.get("vehiculos_secundarios") or []) > 2 or len(data.get("conductores_secundarios") or []) > 2:
            raise ContractError("Se admiten como máximo dos vehículos y dos conductores secundarios")
        indicator = str(data.get("sunat_envio_indicador") or "")
        if indicator == "02" and not data.get("subcontratador_documento_numero"):
            raise ContractError("El indicador 02 requiere subcontratador")
        if indicator == "03" and not data.get("pagador_servicio_documento_numero_identidad"):
            raise ContractError("El indicador 03 requiere pagador tercero")
    return data


def normalize(payload: dict, profile: str = "strict") -> dict:
    """Normalize one request, retaining the historical strict path verbatim."""
    if profile == "strict":
        return _strict_normalize(payload)
    if profile != "legacy_permissive":
        raise ContractError("perfil de compatibilidad no soportado")
    if not isinstance(payload, dict):
        raise ContractError("El cuerpo JSON debe ser un objeto")
    from .legacy import normalize_payload

    data = normalize_payload(
        payload,
        boolean_fields=BOOLEAN_FIELDS | {"dry_run"},
        numeric_fields=NUMERIC_FIELDS,
        date_fields=DATE_FIELDS,
        error_type=ContractError,
    )
    external_series = str(data.get("serie") or "")
    if not external_series.strip():
        raise ContractError("serie es obligatoria")
    try:
        kind = int(data.get("tipo_de_comprobante"))
    except (TypeError, ValueError) as exc:
        raise ContractError("tipo_de_comprobante y numero son obligatorios") from exc
    placeholder = "TTT1" if kind == 7 else "VVV1" if kind == 8 else "F001"
    data["serie"] = placeholder
    normalized = _strict_normalize(data)
    normalized["serie"] = external_series
    normalized["_external_series"] = external_series
    normalized["_external_number"] = normalized["numero"]
    return normalized


def canonical(data: dict) -> str:
    return dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(data: dict) -> str:
    return hashlib.sha256(canonical(data).encode()).hexdigest()
