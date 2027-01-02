"""Translate Nubefact invoice/boleta payloads into the existing fiscal domain.

This module owns the mapping and response construction for documents whose
record of truth is ``SalesOrder`` + ``FiscalEmission``.  It never opens SUNAT
transport and never creates a parallel document store.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session
from systutor.kernel.auth.models import User

from plugins.configuracion.backend.models import ConfigDocumentSeries
from plugins.ventas.backend.models import SalesOrder, SalesOrderEvent, SalesOrderItem
from plugins.ventas.facturacion.backend.models import FiscalEmission

from . import mapper
from .contract import (
    TYPE_CODES,
    as_decimal,
    canonical,
    normalize_customer_document,
    quantize_money,
    quantize_unit_value,
)
from .dates import parse_date

_ROOT = Path(__file__).resolve().parents[4]
_ACCEPTED = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
_STATUS_DESCRIPTIONS = {
    "PENDING": "Pendiente de respuesta de SUNAT",
    "UNKNOWN": "Estado SUNAT desconocido; consultar sin reenviar",
    "REJECTED": "Rechazado por SUNAT",
    "ERROR": "No se pudo preparar el comprobante para SUNAT",
}


class CompatibilityConflict(ValueError):
    """The fiscal identity already exists with different content."""


def _num(value, default=0.0) -> Decimal:
    if value in (None, ""):
        return as_decimal(default)
    return as_decimal(value)


def _canonical_number(value):
    if isinstance(value, bool) or value in (None, ""):
        return value
    if not isinstance(value, (int, float, Decimal)):
        return value
    try:
        number = as_decimal(value)
    except ValueError:
        return value
    if number == 0:
        return Decimal("0")
    return number.normalize()


def _issue_date(value) -> date:
    return parse_date(value)


def document_type_for(data: dict) -> str | None:
    return {1: "FACTURA", 2: "BOLETA"}.get(data.get("tipo_de_comprobante"))


def sunat_type_for(data: dict) -> str:
    return TYPE_CODES[data["tipo_de_comprobante"]]


def _customer_document_type(data: dict) -> str:
    return str(int(data.get("cliente_tipo_de_documento") or 0))


def _tax_affectation_code(item: dict) -> str:
    try:
        return mapper.TAX_CODES.get(int(item.get("tipo_de_igv", 1)), "10")
    except (TypeError, ValueError):
        return "10"


def order_lines(data: dict) -> list[dict]:
    """Normalize Nubefact item vocabulary into SalesOrderItem fields."""
    rate = _num(data.get("porcentaje_de_igv"), 18)
    lines: list[dict] = []
    for item in data.get("items") or []:
        quantity = _num(item.get("cantidad"))
        unit_value = _num(item.get("valor_unitario"))
        subtotal = _num(item.get("subtotal"), quantize_money(quantity * unit_value))
        igv = _num(item.get("igv"), quantize_money(subtotal * rate / Decimal("100")))
        total = _num(item.get("total"), quantize_money(subtotal + igv))
        unit_price = item.get("precio_unitario")
        computed_price = quantize_money(unit_value * (Decimal("1") + rate / Decimal("100")))
        lines.append(
            {
                "description": str(item.get("descripcion") or ""),
                "unit_code": str(item.get("unidad_de_medida") or "NIU"),
                "unit_scheme": None,
                "quantity": quantity,
                "unit_value": unit_value,
                "unit_price": _num(unit_price, computed_price),
                "discount_amount": _num(item.get("descuento")),
                "tax_affectation_code": _tax_affectation_code(item),
                "subtotal": subtotal,
                "tax_amount": igv,
                "line_total": total,
                "tax_rate": rate,
                "product_code": item.get("codigo") or None,
                "sunat_product_code": item.get("codigo_producto_sunat") or None,
                "sunat_product_scheme": None,
                "dispatched_qty": Decimal("0"),
            }
        )
    return lines


def document_view(data: dict) -> dict:
    """The fiscal content that a replay must compare, mirroring sales_mapper."""
    kind = data["tipo_de_comprobante"]
    lines = order_lines(data)
    items = []
    for line in lines:
        mapped = {
            "description": line["description"],
            "quantity": line["quantity"],
            "unit_value": line["unit_value"],
            "discount": line["discount_amount"],
            "subtotal": line["subtotal"],
            "igv": line["tax_amount"],
            "tax_rate": line["tax_rate"],
            "tax_affectation_code": line["tax_affectation_code"],
            "total": line["line_total"],
        }
        optional = {
            "sku": line["product_code"],
            "product_code": line["sunat_product_code"],
            "product_scheme": line["sunat_product_scheme"],
            "unit_code": line["unit_code"],
            "unit_scheme": line["unit_scheme"],
        }
        mapped.update({key: value for key, value in optional.items() if value})
        items.append(mapped)
    totals = {}
    defaults = {
        "taxable": lambda: quantize_money(sum((line["subtotal"] for line in lines), Decimal("0"))),
        "igv": lambda: quantize_money(sum((line["tax_amount"] for line in lines), Decimal("0"))),
        "total": lambda: quantize_money(sum((line["line_total"] for line in lines), Decimal("0"))),
    }
    for source_key, target_key in (
        ("total_gravada", "taxable"),
        ("total_igv", "igv"),
        ("total", "total"),
    ):
        totals[target_key] = _num(data[source_key]) if data.get(source_key) not in (None, "") else defaults[target_key]()
    return {
        "document": {
            "type": "invoice" if kind == 1 else "boleta",
            "serie": data["serie"],
            "number": int(data["numero"]),
            "currency": "PEN",
            "issue_date": _issue_date(data["fecha_de_emision"]).isoformat(),
        },
        "customer": {
            "document_type": "6" if kind == 1 else "1",
            "document_number": normalize_customer_document(data, kind),
            "legal_name": str(data.get("cliente_denominacion") or ""),
            "address": str(data.get("cliente_direccion") or ""),
        },
        "items": items,
        "totals": totals,
    }


def emission_view(emission: FiscalEmission) -> dict | None:
    if not emission.request_payload:
        return None
    try:
        payload = json.loads(emission.request_payload)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return {key: payload.get(key) for key in ("document", "customer", "items", "totals")}


_ITEM_KEYS = (
    "description",
    "quantity",
    "unit_value",
    "discount",
    "subtotal",
    "igv",
    "tax_rate",
    "tax_affectation_code",
    "total",
    "unit_code",
    "sku",
    "product_code",
    "product_scheme",
    "unit_scheme",
)


def _normalized_item(item: dict) -> dict:
    normalized = {}
    for key in _ITEM_KEYS:
        value = item.get(key)
        if value in (None, ""):
            continue
        normalized[key] = _canonical_number(value)
    return normalized


def normalized_view(view: dict | None) -> dict | None:
    if not view:
        return None
    document = view.get("document") or {}
    customer = view.get("customer") or {}
    totals = view.get("totals") or {}
    return {
        "document": {
            key: document.get(key)
            for key in ("type", "serie", "number", "currency", "issue_date")
        },
        "customer": {
            key: customer.get(key)
            for key in ("document_type", "document_number", "legal_name", "address")
        },
        "items": [_normalized_item(item) for item in view.get("items") or []],
        "totals": {
            key: _canonical_number(totals.get(key))
            for key in ("taxable", "igv", "total")
        },
    }


def payload_matches_emission(emission: FiscalEmission, data: dict) -> bool:
    persisted = normalized_view(emission_view(emission))
    if persisted is None:
        return False
    return canonical(persisted) == canonical(normalized_view(document_view(data)))


def find_emission_by_identity(db: Session, integration, data: dict) -> FiscalEmission | None:
    document_type = document_type_for(data)
    if document_type is None:
        return None
    environment = str(getattr(integration, "environment", "") or "").upper()
    return db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.tenant_id == integration.tenant_id,
            FiscalEmission.environment == environment,
            FiscalEmission.document_type == document_type,
            FiscalEmission.document_series == data["serie"],
            FiscalEmission.document_number == int(data["numero"]),
        )
    )


def find_emission_by_reference(db: Session, integration, data: dict) -> FiscalEmission | None:
    """Resolve the document affected by a credit/debit note payload."""
    raw_type = data.get("documento_que_se_modifica_tipo")
    try:
        code = int(raw_type)
    except (TypeError, ValueError):
        code = 0
    document_type = {1: "FACTURA", 2: "BOLETA", 3: "BOLETA"}.get(code)
    if document_type is None:
        return None
    environment = str(getattr(integration, "environment", "") or "").upper()
    return db.scalar(
        select(FiscalEmission).where(
            FiscalEmission.tenant_id == integration.tenant_id,
            FiscalEmission.environment == environment,
            FiscalEmission.document_type == document_type,
            FiscalEmission.document_series == str(data.get("documento_que_se_modifica_serie") or "").upper(),
            FiscalEmission.document_number == int(data.get("documento_que_se_modifica_numero") or 0),
        )
    )


def find_order_by_identity(db: Session, integration, data: dict) -> SalesOrder | None:
    document_type = document_type_for(data)
    if document_type is None:
        return None
    return db.scalar(
        select(SalesOrder).where(
            SalesOrder.tenant_id == integration.tenant_id,
            SalesOrder.document_type == document_type,
            SalesOrder.document_series == data["serie"],
            SalesOrder.document_number == int(data["numero"]),
        )
    )


def _first_user(db: Session, tenant_id: str) -> User | None:
    statement = select(User).where(User.tenant_id == tenant_id)
    active = db.scalar(statement.where(User.is_active.is_(True)).order_by(User.created_at, User.id))
    if active is not None:
        return active
    return db.scalar(statement.order_by(User.created_at, User.id))


def _series(db: Session, tenant_id: str, document_type: str, series: str, *, strict: bool):
    # Lock the series row so concurrent emissions advance next_number
    # monotonically instead of overwriting each other (PostgreSQL).
    row = db.scalar(
        select(ConfigDocumentSeries)
        .where(
            ConfigDocumentSeries.tenant_id == tenant_id,
            ConfigDocumentSeries.document_type == document_type,
            ConfigDocumentSeries.series == series,
        )
        .order_by(ConfigDocumentSeries.branch_id.asc().nullsfirst())
        .with_for_update()
    )
    if strict and (row is None or not row.is_active):
        raise CompatibilityConflict(f"Serie {series} inactiva o inexistente para {document_type}")
    return row


def create_order_from_nubefact(
    db: Session, integration, data: dict, *, strict_series: bool = True
) -> SalesOrder:
    """Create or reuse the SalesOrder that represents one Nubefact identity."""
    existing = find_order_by_identity(db, integration, data)
    if existing is not None:
        return existing

    document_type = document_type_for(data)
    if document_type is None:
        raise CompatibilityConflict("Tipo de comprobante no soportado para venta")
    row = _series(db, integration.tenant_id, document_type, data["serie"], strict=strict_series)
    number = int(data["numero"])
    if row is not None and (row.next_number or 0) < number + 1:
        row.next_number = number + 1

    created_by = _first_user(db, integration.tenant_id)
    if created_by is None:
        raise CompatibilityConflict("No hay usuario del tenant para registrar el comprobante")

    order = SalesOrder(
        tenant_id=integration.tenant_id,
        document_type=document_type,
        customer_name=str(data.get("cliente_denominacion") or ""),
        customer_document_type=_customer_document_type(data),
        customer_document_number=normalize_customer_document(data, int(data.get("tipo_de_comprobante") or 0)),
        customer_address=str(data.get("cliente_direccion") or ""),
        status="CONFIRMED",
        order_date=_issue_date(data["fecha_de_emision"]),
        document_series_id=row.id if row is not None else None,
        document_series=data["serie"],
        document_number=number,
        document_full_number=f"{data['serie']}-{number}",
        created_by=created_by.id,
    )
    order.items = [SalesOrderItem(**line) for line in order_lines(data)]
    order.events = [
        SalesOrderEvent(
            from_status=None,
            to_status="CONFIRMED",
            reason="Comprobante recibido por API Nubefact",
            user_id=created_by.id,
        )
    ]
    db.add(order)
    db.flush()
    return order


def response_base(data: dict, *, status: str = "PENDING") -> dict:
    accepted = status in _ACCEPTED
    description = _STATUS_DESCRIPTIONS.get(status, "Aceptado por SUNAT")
    series = data.get("serie", "")
    number = data.get("numero")
    identity = f"{series}-{number}" if series and number is not None else ""
    message = (
        f"Comprobante {identity} aceptado por SUNAT" if accepted and identity
        else description
    )
    response = {
        # Resumen humano primero: los artefactos Base64 pueden ocupar miles de
        # caracteres y no deben ocultar el resultado fiscal en logs/debuggers.
        "exito": accepted,
        "mensaje": message,
        "aceptada_por_sunat": accepted,
        "tipo_de_comprobante": data.get("tipo_de_comprobante"),
        "serie": series,
        "numero": number,
        "enlace": "",
        "enlace_del_pdf": "",
        "enlace_del_xml": "",
        "enlace_del_cdr": "",
        "sunat_description": description,
        "sunat_note": None,
        "sunat_responsecode": "0" if accepted else None,
        "sunat_soap_error": "",
        "anulado": False,
        "cadena_para_codigo_qr": None,
        "codigo_hash": None,
        "pdf_zip_base64": None,
        "xml_zip_base64": None,
        "cdr_zip_base64": None,
    }
    if data.get("_external_series") is not None:
        response["serie_externa"] = data["_external_series"]
    if data.get("_external_number") is not None and data.get("_external_number") != data.get("numero"):
        response["numero_externo"] = data["_external_number"]
    return response


def observations_text(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if isinstance(value, dict):
        value = value.get("observations") or value.get("notes") or []
    if not isinstance(value, list):
        return None
    notes = []
    for item in value:
        if isinstance(item, dict):
            message = item.get("message") or item.get("descripcion") or item.get("description")
            if message:
                notes.append(str(message))
        elif item:
            notes.append(str(item))
    return "\n".join(notes) or None


def _zip_bytes(name: str, raw: bytes) -> str:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, raw)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def zip_stored_artifact(relative_path: str | None, name: str) -> str | None:
    if not relative_path:
        return None
    path = (_ROOT / relative_path).resolve()
    root = _ROOT.resolve()
    if root not in path.parents or not path.is_file():
        return None
    return _zip_bytes(name, path.read_bytes())


def _zip_signed_xml(emission: FiscalEmission) -> str | None:
    if not emission.xml_path:
        return None
    path = (_ROOT / emission.xml_path).resolve()
    root = _ROOT.resolve()
    if root not in path.parents or not path.is_file():
        return None
    raw = path.read_bytes()
    if emission.xml_signed_hash and hashlib.sha256(raw).hexdigest() != emission.xml_signed_hash:
        return None
    filename = emission.xml_filename or f"{emission.document_series}-{emission.document_number}.xml"
    return _zip_bytes(filename, raw)


def _is_annulled(emission: FiscalEmission) -> bool:
    try:
        db = object_session(emission)
    except Exception:  # noqa: BLE001 - detached/unit doubles are not mapped
        return False
    if db is None:
        return False
    from plugins.fiscal_annulments.backend.services import annulments

    item = annulments.get_by_original(
        db, tenant_id=emission.tenant_id, original_document_id=emission.id
    )
    return bool(item is not None and item.tax_status in _ACCEPTED)


def response_from_emission(data: dict, emission: FiscalEmission) -> dict:
    status = emission.status or "PENDING"
    response = response_base(data, status=status)
    code = emission.cdr_response_code or emission.sunat_code
    response.update(
        {
            "sunat_description": (
                emission.cdr_description
                or emission.sunat_description
                or response["sunat_description"]
            ),
            "sunat_note": observations_text(emission.cdr_observations_json),
            "sunat_responsecode": (
                code if status not in ("PENDING", "SENDING", "UNKNOWN", "ERROR") else None
            ),
            "sunat_soap_error": emission.sunat_error_message or "",
            "cdr_zip_base64": emission.cdr_zip_base64,
            "xml_zip_base64": _zip_signed_xml(emission),
            "codigo_hash": emission.xml_signed_hash,
            "anulado": _is_annulled(emission),
        }
    )
    return response
