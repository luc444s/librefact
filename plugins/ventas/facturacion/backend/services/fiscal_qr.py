"""SUNAT fiscal QR payload and PNG generation from immutable fiscal data.

The payload is the standard 10-field pipe-delimited value printed on Peruvian
electronic receipts.  Its last field is the ``DigestValue`` of the signed XML,
never the file SHA-256 hash.
"""

from __future__ import annotations

import base64
import io
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import segno

from plugins.ventas.facturacion.backend.schemas.preview import FiscalPreviewQr

_PROJECT_ROOT = Path(__file__).resolve().parents[5]

_DOCUMENT_TYPE_CODES = {
    "FACTURA": "01",
    "01": "01",
    "INVOICE": "01",
    "BOLETA": "03",
    "03": "03",
    "NOTA_CREDITO": "07",
    "NOTA DE CREDITO": "07",
    "CREDIT_NOTE": "07",
    "07": "07",
    "NOTA_DEBITO": "08",
    "NOTA DE DEBITO": "08",
    "DEBIT_NOTE": "08",
    "08": "08",
}


def sunat_document_type_code(*values: Any) -> str | None:
    """Map preview/snapshot document type labels to the SUNAT catalogue code."""
    for value in values:
        if value is None:
            continue
        normalized = str(value).strip().upper().replace("_", " ")
        if normalized in _DOCUMENT_TYPE_CODES:
            return _DOCUMENT_TYPE_CODES[normalized]
        underscored = normalized.replace(" ", "_")
        if underscored in _DOCUMENT_TYPE_CODES:
            return _DOCUMENT_TYPE_CODES[underscored]
    return None


def extract_digest_value(xml_content: str | bytes | None) -> str | None:
    """Extract the first ``DigestValue`` text regardless of namespace prefix.

    Returns the exact element text without reformatting.  Any parse failure or
    missing element yields ``None``.
    """
    if not xml_content:
        return None
    try:
        root = ElementTree.fromstring(xml_content)
    except (ElementTree.ParseError, ValueError, TypeError):
        return None
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "DigestValue":
            text = element.text
            if text:
                return text
    return None


def digest_value_from_xml_path(xml_path: str | Path | None, *, root: Path | None = None) -> str | None:
    """Read a persisted signed XML file and return its ``DigestValue``."""
    if not xml_path:
        return None
    candidate = Path(xml_path)
    candidates = [candidate] if candidate.is_absolute() else [
        (root or _PROJECT_ROOT) / candidate,
        Path.cwd() / candidate,
        _PROJECT_ROOT / candidate,
    ]
    for path in candidates:
        try:
            if path.is_file():
                return extract_digest_value(path.read_bytes())
        except OSError:
            continue
    return None


def _format_amount(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite():
        return None
    return f"{amount:.2f}"


def _format_fiscal_date(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return f"{text[8:10]}/{text[5:7]}/{text[0:4]}"
    if len(text) >= 10 and text[2] == "/" and text[5] == "/":
        return text[:10]
    return None


def _format_number(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return f"{number:08d}"


def validate_qr_payload(payload: str | None) -> bool:
    """Validate the 10 fields and the mandatory trailing pipe."""
    if not payload or not payload.endswith("|"):
        return False
    fields = payload.split("|")
    # Ten fields plus the empty item after the trailing pipe.
    return len(fields) == 11 and fields[-1] == "" and all(fields[:-1])


def build_qr_payload(
    *,
    issuer_ruc: Any,
    document_type: Any,
    series: Any,
    number: Any,
    total: Any,
    igv: Any,
    issue_date: Any,
    customer_document_type: Any,
    customer_document_number: Any,
    digest_value: str | None,
) -> str | None:
    """Build the 10-field SUNAT payload or ``None`` when data is incomplete."""
    if not digest_value:
        return None
    ruc = str(issuer_ruc or "").strip()
    type_code = sunat_document_type_code(document_type)
    serie = str(series or "").strip()
    formatted_number = _format_number(number)
    formatted_total = _format_amount(total)
    formatted_igv = _format_amount(igv)
    formatted_date = _format_fiscal_date(issue_date)
    customer_type = str(customer_document_type or "").strip()
    customer_number = str(customer_document_number or "").strip()
    if not all(
        (
            ruc,
            type_code,
            serie,
            formatted_number,
            formatted_total,
            formatted_igv,
            formatted_date,
            customer_type,
            customer_number,
            digest_value,
        )
    ):
        return None
    fields = [
        ruc,
        type_code or "",
        serie,
        formatted_number or "",
        formatted_total or "",
        formatted_igv or "",
        formatted_date or "",
        customer_type,
        customer_number,
        digest_value,
    ]
    payload = "|".join(fields) + "|"
    return payload if validate_qr_payload(payload) else None


def render_qr_png(payload: str) -> bytes:
    """Render the payload as a print-ready PNG (~30 mm at 300 dpi)."""
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=10, border=4)
    return buffer.getvalue()


def build_fiscal_qr(payload: str | None) -> FiscalPreviewQr | None:
    """Return the API-facing QR block (payload + base64 PNG) or ``None``."""
    if not validate_qr_payload(payload):
        return None
    assert payload is not None
    png = render_qr_png(payload)
    return FiscalPreviewQr(
        payload=payload,
        png_base64=base64.b64encode(png).decode("ascii"),
    )


__all__ = [
    "build_fiscal_qr",
    "build_qr_payload",
    "digest_value_from_xml_path",
    "extract_digest_value",
    "render_qr_png",
    "sunat_document_type_code",
    "validate_qr_payload",
]
