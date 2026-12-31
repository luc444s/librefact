"""Server-side rendering of the same printable PDF shown in the fiscal preview.

The layout mirrors ``fiscalDocumentPreview.ts`` so the archived R2 PDF matches
the \"Mostrar factura / Descargar PDF\" representation in the web app.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

from fpdf import FPDF

from plugins.ventas.facturacion.backend.schemas.preview import FiscalDocumentPreviewRead

_UNITS = [
    "CERO", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO",
    "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE", "DIECISEIS",
    "DIECISIETE", "DIECIOCHO", "DIECINUEVE",
]
_TENS = ["", "", "VEINTE", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_HUNDREDS = [
    "", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS",
    "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS",
]


def _below_hundred(value: int) -> str:
    if value < 20:
        return _UNITS[value]
    tens, unit = divmod(value, 10)
    return _TENS[tens] if unit == 0 else f"{_TENS[tens]} Y {_UNITS[unit]}"


def _below_thousand(value: int) -> str:
    if value == 100:
        return "CIEN"
    hundreds, rest = divmod(value, 100)
    prefix = _HUNDREDS[hundreds]
    if rest == 0:
        return prefix
    return f"{prefix} {_below_hundred(rest)}".strip()


def integer_to_spanish_words(value: int) -> str:
    if value == 0:
        return "CERO"
    millions, remainder = divmod(value, 1_000_000)
    thousands, rest = divmod(remainder, 1000)
    parts: list[str] = []
    if millions:
        parts.append("UN MILLON" if millions == 1 else f"{_below_thousand(millions)} MILLONES")
    if thousands:
        parts.append(
            "MIL" if rest == 0 and millions == 0 and thousands == 1
            else f"{_below_thousand(thousands)} MIL"
        )
    if rest:
        parts.append(_below_thousand(rest))
    return " ".join(parts)


def amount_in_words(total: float, currency: str) -> str:
    if currency != "PEN":
        return f"{format_money(total, currency)} {currency}"
    rounded = round(float(total), 2)
    if not math.isfinite(rounded) or rounded < 0 or rounded > 999_999_999:
        return f"{format_money(rounded, currency)} SOLES"
    words = integer_to_spanish_words(math.floor(rounded))
    cents = round((rounded - math.floor(rounded)) * 100) % 100
    return f"SON: {words} CON {cents:02d}/100 SOLES"


def format_money(value: float, currency: str) -> str:
    safe = float(value) if value is not None and math.isfinite(float(value)) else 0.0
    formatted = f"{safe:,.2f}"
    return f"S/ {formatted}" if currency == "PEN" else f"{currency} {formatted}"


def format_number(value: float) -> str:
    safe = float(value) if value is not None and math.isfinite(float(value)) else 0.0
    text = f"{safe:,.4f}".rstrip("0").rstrip(".")
    return text or "0"


def format_fiscal_date(value: Any) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    text = str(value).strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return f"{text[8:10]}/{text[5:7]}/{text[0:4]}"
    return text


def _clean(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.replace("—", "-").replace("\u2013", "-").replace("\u2019", "'").encode(
        "latin-1", "replace"
    ).decode("latin-1")


def _title(kind: str, document_type: str | None) -> str:
    if kind != "invoice":
        return {
            "credit_note": "NOTA DE CRÉDITO ELECTRÓNICA",
            "debit_note": "NOTA DE DÉBITO ELECTRÓNICA",
            "annulment": "CONSTANCIA DE ANULACIÓN",
        }.get(kind, "COMPROBANTE ELECTRÓNICO")
    normalized = (document_type or "").upper()
    if normalized == "BOLETA":
        return "BOLETA ELECTRÓNICA"
    if normalized == "FACTURA":
        return "FACTURA ELECTRÓNICA"
    return "COMPROBANTE ELECTRÓNICO"


class _Renderer:
    def __init__(self, preview: FiscalDocumentPreviewRead):
        self.preview = preview
        self.pdf = FPDF(orientation="P", unit="mm", format="A4")
        self.pdf.set_auto_page_break(False)
        self.pdf.set_margins(12, 12, 12)
        self.page_width = 210.0
        self.page_height = 297.0
        self.margin = 12.0
        self.content_width = self.page_width - self.margin * 2
        self.y = 16.0
        self.pdf.add_page()
        issue_date = preview.document.issue_date
        created = (
            datetime.combine(issue_date, datetime.min.time())
            if isinstance(issue_date, date)
            else datetime(2000, 1, 1)
        )
        self.pdf.set_creation_date(created)
        self.pdf.set_title(_clean(f"{_title(preview.kind, preview.document.document_type)} {preview.document.formatted_number}"))
        self.pdf.set_subject("Representacion impresa del documento fiscal")
        self.pdf.set_creator("LibreFact")

    def ensure(self, height: float) -> None:
        if self.y + height > self.page_height - self.margin - 8:
            self.pdf.add_page()
            self.y = 16.0

    def text(self, x: float, y: float, value: Any, *, align: str = "L", size: float | None = None, bold: bool = False) -> None:
        if size is not None:
            self.pdf.set_font("Helvetica", "B" if bold else "", size)
        text = _clean(value)
        if align == "R":
            x -= self.pdf.get_string_width(text)
        elif align == "C":
            x -= self.pdf.get_string_width(text) / 2
        self.pdf.text(x, y, text)

    def wrap(self, value: Any, width: float) -> list[str]:
        text = _clean(value)
        if not text:
            return [""]
        lines: list[str] = []
        for raw_line in text.splitlines() or [""]:
            words = raw_line.split(" ")
            current = ""
            for word in words:
                candidate = word if not current else f"{current} {word}"
                if self.pdf.get_string_width(candidate) <= width or not current:
                    current = candidate
                else:
                    lines.append(current)
                    current = word
            lines.append(current)
        return lines or [""]

    def write_field(self, label: str, value: Any, size: float = 8.5) -> None:
        text = f"{label}: {value if value not in (None, '') else '—'}"
        self.pdf.set_font("Helvetica", "", size)
        for line in self.wrap(text, self.content_width):
            self.ensure(4.2)
            self.text(self.margin, self.y, line)
            self.y += 4.2

    def block_title(self, title: str) -> None:
        self.ensure(8)
        self.pdf.set_font("Helvetica", "B", 8.5)
        self.text(self.margin, self.y, title.upper())
        self.y += 2
        self.pdf.set_draw_color(140, 140, 140)
        self.pdf.set_line_width(0.25)
        self.pdf.line(self.margin, self.y, self.margin + self.content_width, self.y)
        self.y += 4

    def header(self) -> None:
        preview = self.preview
        document = preview.document
        issuer = preview.issuer
        box_width, box_height, box_y = 70.0, 32.0, 12.0
        box_x = self.page_width - self.margin - box_width
        self.pdf.set_draw_color(0, 0, 0)
        self.pdf.set_line_width(0.4)
        self.pdf.rect(box_x, box_y, box_width, box_height)
        center = box_x + box_width / 2
        self.text(center, box_y + 7, _title(preview.kind, document.document_type), align="C", size=8.5, bold=True)
        self.text(center, box_y + 15, document.formatted_number, align="C", size=13)
        self.text(center, box_y + 22, f"Fecha de emisión: {format_fiscal_date(document.issue_date)}", align="C", size=7.5)
        self.text(center, box_y + 26, f"Moneda: {document.currency}", align="C", size=7.5)
        self.text(center, box_y + 30, f"Ambiente: {document.environment or '—'}", align="C", size=7.5)

        header_y = 18.0
        issuer_width = self.content_width - box_width - 8
        self.pdf.set_font("Helvetica", "B", 13)
        for line in self.wrap(issuer.legal_name or "Emisor", issuer_width):
            self.text(self.margin, header_y, line, size=13, bold=True)
            header_y += 5.5
        self.text(self.margin, header_y, f"RUC: {issuer.ruc or '—'}", size=8.5)
        header_y += 4.2
        self.pdf.set_font("Helvetica", "", 8.5)
        for line in self.wrap(issuer.address or "Dirección no registrada", issuer_width):
            self.text(self.margin, header_y, line, size=8.5)
            header_y += 4.2
        self.y = max(header_y, box_y + box_height) + 7

    def body(self) -> None:
        preview = self.preview
        customer = preview.customer
        totals = preview.totals
        self.block_title("Cliente")
        customer_document = " ".join(
            str(part) for part in (customer.document_type, customer.document_number) if part
        )
        self.write_field("Documento", customer_document or "—")
        self.write_field("Razón social", customer.legal_name or "—")
        self.write_field("Dirección", customer.address or "—")

        if preview.reference:
            ref = preview.reference
            self.block_title("Documento original" if preview.kind == "annulment" else "Documento que modifica")
            self.write_field("Documento", ref.formatted_number or "—")
            self.write_field("Tipo", ref.document_type or "—")
            self.write_field("Motivo / código", ref.reason_code or "—")
            self.write_field("Sustento", ref.reason or "—")

        if preview.annulment:
            ann = preview.annulment
            self.block_title("Comunicación de anulación")
            self.write_field("Identificador", ann.identifier)
            self.write_field("Tipo", ann.communication_type)
            self.write_field("Fecha de generación", format_fiscal_date(ann.generation_date))
            self.write_field("Secuencia", ann.sequence)
            self.write_field("Estado tributario", ann.tax_status or "—")
            self.write_field("Sustento", ann.reason or "—")

        if preview.items:
            self.block_title("Detalle")
            columns = [
                ("Línea", 0, 9, "center"),
                ("Descripción", 9, 64, "left"),
                ("Cant.", 73, 14, "right"),
                ("V. unit.", 87, 22, "right"),
                ("Subtotal", 109, 22, "right"),
                ("IGV", 131, 18, "right"),
                ("Total", 149, 37, "right"),
            ]

            def draw_header() -> None:
                self.ensure(7)
                row_y = self.y
                self.pdf.set_fill_color(240, 240, 240)
                self.pdf.rect(self.margin, row_y, self.content_width, 6.5, style="F")
                self.pdf.set_draw_color(120, 120, 120)
                self.pdf.set_line_width(0.25)
                self.pdf.line(self.margin, row_y + 6.5, self.margin + self.content_width, row_y + 6.5)
                self.pdf.set_font("Helvetica", "B", 6.8)
                for label, offset, width, align in columns:
                    if align == "right":
                        x = self.margin + offset + width
                        self.text(x, row_y + 4.3, label, align="R", size=6.8, bold=True)
                    elif align == "center":
                        x = self.margin + offset + width / 2
                        self.text(x, row_y + 4.3, label, align="C", size=6.8, bold=True)
                    else:
                        self.text(self.margin + offset, row_y + 4.3, label, size=6.8, bold=True)
                self.y += 7

            draw_header()
            for item in preview.items:
                self.pdf.set_font("Helvetica", "", 7.2)
                description_lines = self.wrap(item.description or "", 62)
                row_height = max(6.0, len(description_lines) * 3.4 + 2.5)
                before_page = self.pdf.page_no()
                self.ensure(row_height)
                if self.pdf.page_no() != before_page:
                    draw_header()
                row_y = self.y
                self.pdf.set_font("Helvetica", "", 7.2)
                self.text(self.margin + 4.5, row_y + 4, str(item.line), align="C", size=7.2)
                for index, line in enumerate(description_lines):
                    self.text(self.margin + 9, row_y + 4 + index * 3.4, line, size=7.2)
                self.text(self.margin + 87, row_y + 4, format_number(item.quantity), align="R", size=7.2)
                self.text(self.margin + 109, row_y + 4, format_money(item.unit_value, totals.currency), align="R", size=7.2)
                self.text(self.margin + 131, row_y + 4, format_money(item.subtotal, totals.currency), align="R", size=7.2)
                self.text(self.margin + 149, row_y + 4, format_money(item.igv, totals.currency), align="R", size=7.2)
                self.text(self.margin + 186, row_y + 4, format_money(item.total, totals.currency), align="R", size=7.2)
                self.pdf.set_draw_color(170, 170, 170)
                self.pdf.line(self.margin, row_y + row_height, self.margin + self.content_width, row_y + row_height)
                self.y += row_height

        self.ensure(28)
        totals_width = 72.0
        totals_x = self.margin + self.content_width - totals_width
        self.pdf.set_draw_color(0, 0, 0)
        self.pdf.set_line_width(0.3)
        self.pdf.line(totals_x, self.y, self.margin + self.content_width, self.y)
        self.y += 5
        rows = [
            ("Base gravada", format_money(totals.taxable, totals.currency), False),
            ("IGV", format_money(totals.igv, totals.currency), False),
            ("Descuento", format_money(totals.discount, totals.currency), False),
            ("TOTAL", format_money(totals.total, totals.currency), True),
        ]
        for label, value, is_total in rows:
            self.pdf.set_font("Helvetica", "B" if is_total else "", 9.5 if is_total else 8.5)
            self.text(totals_x, self.y, label, size=9.5 if is_total else 8.5, bold=is_total)
            self.text(self.margin + self.content_width, self.y, value, align="R", size=9.5 if is_total else 8.5, bold=is_total)
            self.y += 5 if is_total else 4.5
        self.pdf.line(totals_x, self.y - 1, self.margin + self.content_width, self.y - 1)

        self.pdf.set_font("Helvetica", "B", 8)
        for line in self.wrap(amount_in_words(totals.total, totals.currency), self.content_width):
            self.ensure(4.2)
            self.text(self.margin, self.y, line, size=8, bold=True)
            self.y += 4.2

        status_rows = [
            ("Estado de transporte", preview.status.transport_status),
            ("Estado tributario", preview.status.tax_status),
            ("Código SUNAT", preview.status.sunat_code),
            ("Descripción SUNAT", preview.status.sunat_description),
            ("Código CDR", preview.status.cdr_code),
            ("Descripción CDR", preview.status.cdr_description),
            ("Ticket", preview.status.ticket),
        ]
        status_rows = [(label, value) for label, value in status_rows if value]
        if status_rows:
            self.block_title("Estado SUNAT")
            for label, value in status_rows:
                self.write_field(label, value, 8)

        if preview.certificate:
            cert = preview.certificate
            self.block_title("Certificado digital")
            self.write_field("RUC", cert.ruc, 7.5)
            self.write_field("Razón social", cert.legal_name, 7.5)
            self.write_field("Subject", cert.subject, 7.5)
            self.write_field("Issuer", cert.issuer, 7.5)
            self.write_field("Serie", cert.serial, 7.5)
            self.write_field("Vigente desde", format_fiscal_date(cert.not_before), 7.5)
            self.write_field("Vigente hasta", format_fiscal_date(cert.not_after), 7.5)
            self.write_field("Huella SHA-256", cert.fingerprint_sha256, 7.5)

    def render(self) -> bytes:
        self.header()
        self.body()
        return bytes(self.pdf.output())


def render_fiscal_document_pdf(preview: FiscalDocumentPreviewRead) -> bytes:
    return _Renderer(preview).render()


__all__ = [
    "amount_in_words",
    "format_fiscal_date",
    "format_money",
    "render_fiscal_document_pdf",
]
