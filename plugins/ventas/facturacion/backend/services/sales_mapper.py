from __future__ import annotations

import json
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.ventas.backend.models import SalesOrder

_PROJECT_ROOT = Path(__file__).resolve().parents[5]  # plugins/ventas/facturacion/backend/services/ → librefact/
_ENV_FILE = _PROJECT_ROOT / ".env"
_MONEY_QUANTUM = Decimal("0.01")
_UNIT_VALUE_QUANTUM = Decimal("0.0001")


def _decimal(value, default: str | None = None) -> Decimal:
    if value in (None, ""):
        if default is None:
            return Decimal("0")
        value = default
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, bool):
        raise ValueError("Valor numérico inválido")
    else:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("Valor numérico inválido") from exc
    if not number.is_finite():
        raise ValueError("Valor numérico inválido")
    return number


def _money(value, default: str | None = None) -> Decimal:
    return _decimal(value, default).quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _unit_value(value, default: str | None = None) -> Decimal:
    return _decimal(value, default).quantize(_UNIT_VALUE_QUANTUM, rounding=ROUND_HALF_UP)


def _json_number(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("Decimal no finito")
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        text = "0"
    return text


def _encode_json(value, *, sort_keys: bool, separators: tuple[str, str], ensure_ascii: bool) -> str:
    item_separator, key_separator = separators
    if isinstance(value, Decimal):
        return _json_number(value)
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
    """JSON serialization where Decimal is emitted as a JSON number."""
    if separators is None:
        separators = (", ", ": ")
    return _encode_json(value, sort_keys=sort_keys, separators=separators, ensure_ascii=ensure_ascii)


def _boleta_document_number(document_type: str, document_number: str) -> str:
    if document_type != "BOLETA":
        return document_number
    stripped = document_number.strip()
    if stripped.upper() in ("VARIOS", "00000000"):
        return "00000000"
    return document_number


def _load_env() -> None:
    """Load missing SUNAT settings from .env at project root."""
    if not _ENV_FILE.exists():
        return
    for raw_line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip()


def _get_tenant_config(db: Session, *, tenant_id: str) -> dict:
    """Retrieve issuer identity from the tenant's configured certificate."""
    _load_env()
    certificate = db.scalar(
        select(ConfigSunatCertificate).where(
            ConfigSunatCertificate.tenant_id == tenant_id
        )
    )
    if certificate is None:
        raise ValueError(
            "No hay certificado SUNAT configurado para el tenant; "
            "cárguelo desde Configuración antes de emitir"
        )
    ruc = str(certificate.ruc)
    organization = re.search(r"(?:^|/)O=([^/]+)", str(certificate.subject or ""))
    legal_name = (
        organization.group(1).strip()
        if organization
        else os.environ.get("LIBREFACT_SUNAT_ISSUER_LEGAL_NAME", "").strip()
    )
    address = _get_issuer_address_config()
    return {
        "ruc": ruc,
        "legal_name": legal_name or f"RUC {ruc}",
        "address": address,
    }


def _get_issuer_address_config() -> dict:
    legacy_address = os.environ.get("LIBREFACT_SUNAT_ISSUER_ADDRESS", "")
    address = {
        "ubigueo": os.environ.get("LIBREFACT_SUNAT_ISSUER_UBIGEO", ""),
        "cod_local": os.environ.get("LIBREFACT_SUNAT_ISSUER_COD_LOCAL", "0000") or "0000",
        "direccion": os.environ.get("LIBREFACT_SUNAT_ISSUER_DIRECCION", ""),
        "departamento": os.environ.get("LIBREFACT_SUNAT_ISSUER_DEPARTAMENTO", ""),
        "provincia": os.environ.get("LIBREFACT_SUNAT_ISSUER_PROVINCIA", ""),
        "distrito": os.environ.get("LIBREFACT_SUNAT_ISSUER_DISTRITO", ""),
        "codigo_pais": os.environ.get("LIBREFACT_SUNAT_ISSUER_PAIS", "PE") or "PE",
    }
    if any(value for key, value in address.items() if key not in {"cod_local", "codigo_pais"}):
        return address
    return {"cod_local": "0000", "direccion": legacy_address or "Sin direccion", "codigo_pais": "PE"}


def map_order_to_adapter_payload(db: Session, *, order: SalesOrder) -> dict:
    """Map a SalesOrder to the adapter emit payload."""
    config = _get_tenant_config(db, tenant_id=order.tenant_id)

    doc_type = "invoice" if order.document_type == "FACTURA" else "boleta"
    cust_doc_type = "6" if order.document_type == "FACTURA" else "1"
    cust_doc_number = order.customer_document_number or ""
    cust_name = order.customer_name or ""

    if order.document_type == "FACTURA" and (not cust_doc_number or len(cust_doc_number) != 11):
        raise ValueError(f"La factura requiere RUC del cliente (11 dígitos). Actual: '{cust_doc_number}'")
    cust_doc_number = _boleta_document_number(order.document_type, cust_doc_number)

    items = []
    total_taxable = Decimal("0")
    total_igv = Decimal("0")
    total_total = Decimal("0")

    for item in order.items:
        quantity = _decimal(item.quantity)
        tax_rate = _decimal(item.tax_rate)
        unit_value = _unit_value(item.unit_value)
        igv_line = _money(item.tax_amount)
        total_line = _money(item.line_total)
        subtotal = _money(item.subtotal)
        discount = _money(item.discount_amount)

        payload_item = {
            "description": item.description,
            "quantity": quantity,
            "unit_value": unit_value,
            "discount": discount,
            "subtotal": subtotal,
            "igv": igv_line,
            "tax_rate": tax_rate,
            "tax_affectation_code": item.tax_affectation_code,
            "total": total_line,
        }
        item_codes = {
            "sku": item.product_code,
            "product_code": item.sunat_product_code,
            "product_scheme": item.sunat_product_scheme,
            "unit_code": item.unit_code,
            "unit_scheme": item.unit_scheme,
        }
        for payload_key, value in item_codes.items():
            if value:
                payload_item[payload_key] = value
        items.append(payload_item)
        total_taxable += subtotal
        total_igv += igv_line
        total_total += total_line

    total_taxable = _money(total_taxable)
    total_igv = _money(total_igv)
    total_total = _money(total_total)

    order_date: date = order.order_date

    return {
        "tax_authority": {
            "country": "PE",
            "code": "SUNAT",
            "provider": "greenter",
        },
        "document": {
            "type": doc_type,
            "serie": order.document_series or "",
            "number": order.document_number or 0,
            "currency": "PEN",
            "issue_date": order_date.isoformat(),
        },
        "issuer": {
            "ruc": config["ruc"],
            "legal_name": config["legal_name"],
            "address": config["address"],
        },
        "customer": {
            "document_type": cust_doc_type,
            "document_number": cust_doc_number,
            "legal_name": cust_name,
            "address": order.customer_address or "",
        },
        "items": items,
        "totals": {
            "taxable": total_taxable,
            "igv": total_igv,
            "total": total_total,
        },
    }
