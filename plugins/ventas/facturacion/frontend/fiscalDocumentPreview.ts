import type { jsPDF as JsPdfDocument } from "jspdf";

import type {
  FiscalDocumentPreview,
  FiscalPreviewKind,
} from "./api";

const UNITS = [
  "CERO",
  "UNO",
  "DOS",
  "TRES",
  "CUATRO",
  "CINCO",
  "SEIS",
  "SIETE",
  "OCHO",
  "NUEVE",
  "DIEZ",
  "ONCE",
  "DOCE",
  "TRECE",
  "CATORCE",
  "QUINCE",
  "DIECISEIS",
  "DIECISIETE",
  "DIECIOCHO",
  "DIECINUEVE",
];

const TENS = [
  "",
  "",
  "VEINTE",
  "TREINTA",
  "CUARENTA",
  "CINCUENTA",
  "SESENTA",
  "SETENTA",
  "OCHENTA",
  "NOVENTA",
];

const HUNDREDS = [
  "",
  "CIENTO",
  "DOSCIENTOS",
  "TRESCIENTOS",
  "CUATROCIENTOS",
  "QUINIENTOS",
  "SEISCIENTOS",
  "SETECIENTOS",
  "OCHOCIENTOS",
  "NOVECIENTOS",
];

const KIND_TITLES: Record<FiscalPreviewKind, string> = {
  invoice: "COMPROBANTE ELECTRÓNICO",
  credit_note: "NOTA DE CRÉDITO ELECTRÓNICA",
  debit_note: "NOTA DE DÉBITO ELECTRÓNICA",
  annulment: "CONSTANCIA DE ANULACIÓN",
};

const KIND_DESCRIPTIONS: Record<FiscalPreviewKind, string> = {
  invoice: "Vista previa del comprobante emitido",
  credit_note: "Vista previa de la nota de crédito emitida",
  debit_note: "Vista previa de la nota de débito emitida",
  annulment: "Constancia de la comunicación de anulación fiscal",
};

export function fiscalPreviewTitle(
  kind: FiscalPreviewKind,
  documentType?: string | null,
): string {
  if (kind !== "invoice") return KIND_TITLES[kind];
  const normalized = (documentType ?? "").toUpperCase();
  if (normalized === "BOLETA") return "BOLETA ELECTRÓNICA";
  if (normalized === "FACTURA") return "FACTURA ELECTRÓNICA";
  return KIND_TITLES.invoice;
}

export function fiscalPreviewDescription(kind: FiscalPreviewKind): string {
  return KIND_DESCRIPTIONS[kind];
}

function belowHundred(value: number): string {
  if (value < 20) return UNITS[value];
  const tens = Math.floor(value / 10);
  const unit = value % 10;
  return unit === 0 ? TENS[tens] : `${TENS[tens]} Y ${UNITS[unit]}`;
}

function belowThousand(value: number): string {
  if (value === 100) return "CIEN";
  const hundreds = Math.floor(value / 100);
  const rest = value % 100;
  const prefix = HUNDREDS[hundreds];
  if (rest === 0) return prefix;
  return prefix ? `${prefix} ${belowHundred(rest)}` : belowHundred(rest);
}

function integerToSpanishWords(value: number): string | null {
  if (!Number.isFinite(value) || value < 0 || value > 999_999_999) return null;
  const integer = Math.floor(value);
  if (integer === 0) return "CERO";
  const millions = Math.floor(integer / 1_000_000);
  const thousands = Math.floor((integer % 1_000_000) / 1000);
  const rest = integer % 1000;
  const parts: string[] = [];
  if (millions > 0) {
    parts.push(
      millions === 1 ? "UN MILLON" : `${belowThousand(millions)} MILLONES`,
    );
  }
  if (thousands > 0) {
    parts.push(rest === 0 && millions === 0 && thousands === 1
      ? "MIL"
      : `${belowThousand(thousands)} MIL`);
  }
  if (rest > 0) parts.push(belowThousand(rest));
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

export function amountInWords(total: number, currency: string): string {
  if (currency !== "PEN") {
    return `${formatMoney(total, currency)} ${currency}`;
  }
  if (!Number.isFinite(total)) {
    return `${formatMoney(total, currency)} SOLES`;
  }
  const rounded = Math.round(total * 100) / 100;
  const words = integerToSpanishWords(rounded);
  if (words === null) return `${formatMoney(rounded, currency)} SOLES`;
  const cents = Math.round((rounded - Math.floor(rounded)) * 100) % 100;
  return `SON: ${words} CON ${String(cents).padStart(2, "0")}/100 SOLES`;
}

export function formatMoney(value: number, currency: string): string {
  const safe = Number.isFinite(value) ? value : 0;
  const formatted = safe.toLocaleString("es-PE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency === "PEN" ? `S/ ${formatted}` : `${currency} ${formatted}`;
}

function formatNumber(value: number): string {
  const safe = Number.isFinite(value) ? value : 0;
  return safe.toLocaleString("es-PE", { maximumFractionDigits: 4 });
}

export function formatFiscalDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

export function escapeHtml(value: unknown): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeFileName(value: string): string {
  return value.replace(/[\\/:*?"<>|]/g, "-").replace(/\s+/g, "-");
}

export function fiscalPreviewPdfFilename(preview: FiscalDocumentPreview): string {
  const formatted = preview.document.formatted_number || "documento";
  if (preview.kind === "credit_note") {
    return safeFileName(`NOTA-CREDITO-${formatted}.pdf`);
  }
  if (preview.kind === "debit_note") {
    return safeFileName(`NOTA-DEBITO-${formatted}.pdf`);
  }
  if (preview.kind === "annulment") {
    return safeFileName(
      `${preview.annulment?.identifier || formatted}.pdf`,
    );
  }
  return safeFileName(`${formatted}.pdf`);
}

function renderItems(preview: FiscalDocumentPreview): string {
  if (preview.items.length === 0) return "";
  const rows = preview.items
    .map(
      (item) => `<tr>
        <td class="center">${escapeHtml(item.line)}</td>
        <td>${escapeHtml(item.description)}</td>
        <td class="right">${escapeHtml(formatNumber(item.quantity))}</td>
        <td class="right">${escapeHtml(formatMoney(item.unit_value, preview.totals.currency))}</td>
        <td class="right">${escapeHtml(formatMoney(item.subtotal, preview.totals.currency))}</td>
        <td class="right">${escapeHtml(formatMoney(item.igv, preview.totals.currency))}</td>
        <td class="right">${escapeHtml(formatMoney(item.total, preview.totals.currency))}</td>
        <td class="right">${escapeHtml(formatNumber(item.tax_rate))}%</td>
        <td class="center">${escapeHtml(item.tax_affectation_code)}</td>
      </tr>`,
    )
    .join("");
  return `<section class="block">
    <h2>Detalle</h2>
    <table class="items">
      <thead>
        <tr>
          <th>Línea</th>
          <th>Descripción</th>
          <th class="right">Cantidad</th>
          <th class="right">Valor unit.</th>
          <th class="right">Subtotal</th>
          <th class="right">IGV</th>
          <th class="right">Total</th>
          <th class="right">Tasa</th>
          <th>Afectación</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  </section>`;
}

function renderReference(preview: FiscalDocumentPreview): string {
  if (!preview.reference) return "";
  const reference = preview.reference;
  const label =
    preview.kind === "annulment"
      ? "Documento original"
      : "Documento que modifica";
  return `<section class="block">
    <h2>${escapeHtml(label)}</h2>
    <dl class="data-grid">
      <div><dt>Documento</dt><dd>${escapeHtml(reference.formatted_number || "—")}</dd></div>
      <div><dt>Tipo</dt><dd>${escapeHtml(reference.document_type || "—")}</dd></div>
      <div><dt>Motivo / código</dt><dd>${escapeHtml(reference.reason_code || "—")}</dd></div>
      <div class="wide"><dt>Sustento</dt><dd>${escapeHtml(reference.reason || "—")}</dd></div>
    </dl>
  </section>`;
}

function renderAnnulment(preview: FiscalDocumentPreview): string {
  if (!preview.annulment) return "";
  const annulment = preview.annulment;
  return `<section class="block annulment">
    <h2>Comunicación de anulación</h2>
    <dl class="data-grid">
      <div><dt>Identificador</dt><dd>${escapeHtml(annulment.identifier)}</dd></div>
      <div><dt>Tipo de comunicación</dt><dd>${escapeHtml(annulment.communication_type)}</dd></div>
      <div><dt>Fecha de generación</dt><dd>${escapeHtml(formatFiscalDate(annulment.generation_date))}</dd></div>
      <div><dt>Secuencia</dt><dd>${escapeHtml(annulment.sequence)}</dd></div>
      <div><dt>Motivo / código</dt><dd>${escapeHtml(annulment.reason_code || "—")}</dd></div>
      <div><dt>Estado tributario</dt><dd>${escapeHtml(annulment.tax_status || "—")}</dd></div>
      <div class="wide"><dt>Sustento</dt><dd>${escapeHtml(annulment.reason || "—")}</dd></div>
    </dl>
  </section>`;
}

function renderStatus(preview: FiscalDocumentPreview): string {
  const status = preview.status;
  const rows = [
    ["Estado de transporte", status.transport_status],
    ["Estado tributario", status.tax_status],
    ["Código SUNAT", status.sunat_code],
    ["Descripción SUNAT", status.sunat_description],
    ["Código CDR", status.cdr_code],
    ["Descripción CDR", status.cdr_description],
    ["Ticket", status.ticket],
  ].filter(([, value]) => value);
  if (rows.length === 0) return "";
  return `<section class="block">
    <h2>Estado SUNAT</h2>
    <dl class="data-grid">
      ${rows
        .map(
          ([label, value]) =>
            `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`,
        )
        .join("")}
    </dl>
  </section>`;
}

function renderCertificate(preview: FiscalDocumentPreview): string {
  const certificate = preview.certificate;
  if (!certificate) return "";
  const rows = [
    ["RUC", certificate.ruc],
    ["Razón social", certificate.legal_name],
    ["Subject", certificate.subject],
    ["Issuer", certificate.issuer],
    ["Serie", certificate.serial],
    ["Vigente desde", formatFiscalDate(certificate.not_before)],
    ["Vigente hasta", formatFiscalDate(certificate.not_after)],
    ["Huella SHA-256", certificate.fingerprint_sha256],
  ].filter(([, value]) => value);
  return `<footer class="certificate">
    <h2>Certificado digital</h2>
    <dl class="data-grid">
      ${rows
        .map(
          ([label, value]) =>
            `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`,
        )
        .join("")}
    </dl>
  </footer>`;
}

function renderTotals(preview: FiscalDocumentPreview): string {
  const { totals } = preview;
  return `<section class="totals-wrap">
    <table class="totals">
      <tbody>
        <tr><th>Base gravada</th><td>${escapeHtml(formatMoney(totals.taxable, totals.currency))}</td></tr>
        <tr><th>IGV</th><td>${escapeHtml(formatMoney(totals.igv, totals.currency))}</td></tr>
        <tr><th>Descuento</th><td>${escapeHtml(formatMoney(totals.discount, totals.currency))}</td></tr>
        <tr class="grand-total"><th>Total</th><td>${escapeHtml(formatMoney(totals.total, totals.currency))}</td></tr>
      </tbody>
    </table>
    <p class="amount-words">${escapeHtml(amountInWords(totals.total, totals.currency))}</p>
  </section>`;
}

export function buildFiscalDocumentHtml(preview: FiscalDocumentPreview): string {
  const title = fiscalPreviewTitle(preview.kind, preview.document.document_type);
  const document = preview.document;
  const issuer = preview.issuer;
  const customer = preview.customer;
  return `<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="color-scheme" content="light">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(`${title} ${document.formatted_number}`)}</title>
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #ffffff;
      color: #000000;
      font-family: Arial, Helvetica, sans-serif;
      font-size: 12px;
      line-height: 1.4;
    }
    .sheet {
      width: 100%;
      max-width: 960px;
      margin: 0 auto;
      padding: 28px;
      background: #ffffff;
      color: #000000;
    }
    h1, h2, p { margin: 0; }
    h1 { font-size: 18px; text-transform: uppercase; }
    h2 {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 1px;
      border-bottom: 1px solid #999999;
      padding-bottom: 4px;
      margin-bottom: 8px;
    }
    .top {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 16px;
      border-bottom: 2px solid #000000;
      padding-bottom: 14px;
    }
    .issuer { flex: 1 1 380px; }
    .issuer p { color: #333333; margin-top: 2px; }
    .fiscal-box {
      flex: 0 1 300px;
      border: 2px solid #000000;
      padding: 12px;
      text-align: center;
    }
    .fiscal-box .doc-kind { font-weight: bold; text-transform: uppercase; }
    .fiscal-box .doc-number { font-size: 20px; font-weight: bold; margin: 6px 0; }
    .fiscal-box .meta { color: #333333; font-size: 11px; }
    .block { margin-top: 16px; }
    .data-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px 18px;
      margin: 0;
    }
    .data-grid .wide { grid-column: 1 / -1; }
    dt { color: #555555; font-size: 10px; text-transform: uppercase; }
    dd { margin: 0; color: #000000; }
    table { width: 100%; border-collapse: collapse; }
    .items th, .items td {
      border: 1px solid #999999;
      padding: 6px;
      vertical-align: top;
    }
    .items th { background: #f2f2f2; color: #000000; font-size: 10px; text-transform: uppercase; }
    .right { text-align: right; }
    .center { text-align: center; }
    .totals-wrap {
      margin-top: 16px;
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 16px;
    }
    .totals { width: 280px; }
    .totals th, .totals td {
      border-bottom: 1px solid #999999;
      padding: 5px 6px;
      text-align: right;
    }
    .totals th { text-align: left; color: #333333; font-weight: normal; }
    .totals .grand-total th, .totals .grand-total td {
      border-bottom: 2px solid #000000;
      font-weight: bold;
      font-size: 14px;
    }
    .amount-words {
      flex: 1 1 100%;
      text-align: right;
      border: 1px solid #999999;
      padding: 8px;
      font-weight: bold;
      text-transform: uppercase;
    }
    .annulment { border: 2px solid #000000; padding: 12px; }
    .certificate {
      margin-top: 24px;
      border-top: 1px solid #999999;
      padding-top: 10px;
      color: #333333;
      font-size: 10px;
    }
    @media print {
      body { margin: 0; }
      .sheet { max-width: none; padding: 0; box-shadow: none; }
    }
  </style>
</head>
<body>
  <main class="sheet">
    <header class="top">
      <div class="issuer">
        <h1>${escapeHtml(issuer.legal_name || "Emisor")}</h1>
        <p>RUC: ${escapeHtml(issuer.ruc || "—")}</p>
        <p>${escapeHtml(issuer.address || "Dirección no registrada")}</p>
      </div>
      <div class="fiscal-box">
        <p class="doc-kind">${escapeHtml(title)}</p>
        <p class="doc-number">${escapeHtml(document.formatted_number)}</p>
        <p class="meta">Fecha de emisión: ${escapeHtml(formatFiscalDate(document.issue_date))}</p>
        <p class="meta">Moneda: ${escapeHtml(document.currency)}</p>
        <p class="meta">Ambiente: ${escapeHtml(document.environment || "—")}</p>
      </div>
    </header>

    <section class="block">
      <h2>Cliente</h2>
      <dl class="data-grid">
        <div><dt>Documento</dt><dd>${escapeHtml(customer.document_type || "—")} ${escapeHtml(customer.document_number || "")}</dd></div>
        <div><dt>Razón social</dt><dd>${escapeHtml(customer.legal_name || "—")}</dd></div>
        <div class="wide"><dt>Dirección</dt><dd>${escapeHtml(customer.address || "—")}</dd></div>
      </dl>
    </section>

    ${renderReference(preview)}
    ${renderAnnulment(preview)}
    ${renderItems(preview)}
    ${renderTotals(preview)}
    ${renderStatus(preview)}
    ${renderCertificate(preview)}
  </main>
</body>
</html>`;
}

export function buildFiscalDocumentPdf(
  preview: FiscalDocumentPreview,
  doc: JsPdfDocument,
): void {
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 12;
  const contentWidth = pageWidth - margin * 2;
  const title = fiscalPreviewTitle(preview.kind, preview.document.document_type);
  const { document, issuer, customer, totals } = preview;
  let y = 16;

  const ensure = (height: number) => {
    if (y + height > pageHeight - margin - 8) {
      doc.addPage();
      y = 16;
    }
  };

  const writeField = (label: string, value: string | number | null | undefined, size = 8.5) => {
    const text = `${label}: ${value ?? "—"}`;
    const lines = doc.splitTextToSize(text, contentWidth);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(size);
    for (const line of lines) {
      ensure(4.2);
      doc.text(line, margin, y);
      y += 4.2;
    }
  };

  const drawBlockTitle = (text: string) => {
    ensure(8);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8.5);
    doc.text(text.toUpperCase(), margin, y);
    y += 2;
    doc.setDrawColor(140);
    doc.setLineWidth(0.25);
    doc.line(margin, y, margin + contentWidth, y);
    y += 4;
  };

  const boxWidth = 70;
  const boxX = pageWidth - margin - boxWidth;
  const boxY = 12;
  const boxHeight = 32;
  doc.setDrawColor(0);
  doc.setLineWidth(0.4);
  doc.rect(boxX, boxY, boxWidth, boxHeight);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(8.5);
  doc.text(title, boxX + boxWidth / 2, boxY + 7, { align: "center" });
  doc.setFontSize(13);
  doc.text(document.formatted_number, boxX + boxWidth / 2, boxY + 15, { align: "center" });
  doc.setFont("helvetica", "normal");
  doc.setFontSize(7.5);
  doc.text(`Fecha de emisión: ${formatFiscalDate(document.issue_date)}`, boxX + boxWidth / 2, boxY + 22, { align: "center" });
  doc.text(`Moneda: ${document.currency}`, boxX + boxWidth / 2, boxY + 26, { align: "center" });
  doc.text(`Ambiente: ${document.environment || "—"}`, boxX + boxWidth / 2, boxY + 30, { align: "center" });

  let headerY = 18;
  const issuerWidth = contentWidth - boxWidth - 8;
  const issuerLines = doc.splitTextToSize(issuer.legal_name || "Emisor", issuerWidth);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(13);
  for (const line of issuerLines) {
    doc.text(line, margin, headerY);
    headerY += 5.5;
  }
  doc.setFont("helvetica", "normal");
  doc.setFontSize(8.5);
  doc.text(`RUC: ${issuer.ruc || "—"}`, margin, headerY);
  headerY += 4.2;
  const addressLines = doc.splitTextToSize(
    issuer.address || "Dirección no registrada",
    issuerWidth,
  );
  for (const line of addressLines) {
    doc.text(line, margin, headerY);
    headerY += 4.2;
  }
  y = Math.max(headerY, boxY + boxHeight) + 7;

  drawBlockTitle("Cliente");
  const customerDocument = [customer.document_type, customer.document_number].filter(Boolean).join(" ");
  writeField("Documento", customerDocument || "—");
  writeField("Razón social", customer.legal_name || "—");
  writeField("Dirección", customer.address || "—");

  if (preview.reference) {
    drawBlockTitle(preview.kind === "annulment" ? "Documento original" : "Documento que modifica");
    writeField("Documento", preview.reference.formatted_number || "—");
    writeField("Tipo", preview.reference.document_type || "—");
    writeField("Motivo / código", preview.reference.reason_code || "—");
    writeField("Sustento", preview.reference.reason || "—");
  }

  if (preview.annulment) {
    drawBlockTitle("Comunicación de anulación");
    writeField("Identificador", preview.annulment.identifier);
    writeField("Tipo", preview.annulment.communication_type);
    writeField("Fecha de generación", formatFiscalDate(preview.annulment.generation_date));
    writeField("Secuencia", preview.annulment.sequence);
    writeField("Estado tributario", preview.annulment.tax_status || "—");
    writeField("Sustento", preview.annulment.reason || "—");
  }

  if (preview.items.length > 0) {
    drawBlockTitle("Detalle");
    const columns = [
      { label: "Línea", x: 0, width: 9, align: "center" as const },
      { label: "Descripción", x: 9, width: 64, align: "left" as const },
      { label: "Cant.", x: 73, width: 14, align: "right" as const },
      { label: "V. unit.", x: 87, width: 22, align: "right" as const },
      { label: "Subtotal", x: 109, width: 22, align: "right" as const },
      { label: "IGV", x: 131, width: 18, align: "right" as const },
      { label: "Total", x: 149, width: 37, align: "right" as const },
    ];

    const drawItemsHeader = () => {
      ensure(7);
      const rowY = y;
      doc.setFillColor("#f0f0f0");
      doc.rect(margin, rowY, contentWidth, 6.5, "F");
      doc.setDrawColor(120);
      doc.setLineWidth(0.25);
      doc.line(margin, rowY + 6.5, margin + contentWidth, rowY + 6.5);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(6.8);
      for (const column of columns) {
        const x = margin + column.x + (column.align === "right" ? column.width : column.align === "center" ? column.width / 2 : 0);
        doc.text(column.label, x, rowY + 4.3, { align: column.align });
      }
      y += 7;
    };

    drawItemsHeader();
    for (const item of preview.items) {
      const descriptionLines: string[] = doc.splitTextToSize(item.description || "", 62);
      const rowHeight = Math.max(6, descriptionLines.length * 3.4 + 2.5);
      const beforePage = doc.getNumberOfPages();
      ensure(rowHeight);
      if (doc.getNumberOfPages() !== beforePage) drawItemsHeader();
      const rowY = y;
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.2);
      doc.text(String(item.line), margin + 4.5, rowY + 4, { align: "center" });
      descriptionLines.forEach((line, index) => {
        doc.text(line, margin + 9, rowY + 4 + index * 3.4);
      });
      doc.text(formatNumber(item.quantity), margin + 73 + 14, rowY + 4, { align: "right" });
      doc.text(formatMoney(item.unit_value, totals.currency), margin + 87 + 22, rowY + 4, { align: "right" });
      doc.text(formatMoney(item.subtotal, totals.currency), margin + 109 + 22, rowY + 4, { align: "right" });
      doc.text(formatMoney(item.igv, totals.currency), margin + 131 + 18, rowY + 4, { align: "right" });
      doc.text(formatMoney(item.total, totals.currency), margin + 149 + 37, rowY + 4, { align: "right" });
      doc.setDrawColor(170);
      doc.line(margin, rowY + rowHeight, margin + contentWidth, rowY + rowHeight);
      y += rowHeight;
    }
  }

  ensure(28);
  const totalsWidth = 72;
  const totalsX = margin + contentWidth - totalsWidth;
  doc.setDrawColor(0);
  doc.setLineWidth(0.3);
  doc.line(totalsX, y, margin + contentWidth, y);
  y += 5;
  const totalRows = [
    ["Base gravada", formatMoney(totals.taxable, totals.currency)],
    ["IGV", formatMoney(totals.igv, totals.currency)],
    ["Descuento", formatMoney(totals.discount, totals.currency)],
    ["TOTAL", formatMoney(totals.total, totals.currency)],
  ];
  for (const [label, value] of totalRows) {
    const isTotal = label === "TOTAL";
    doc.setFont("helvetica", isTotal ? "bold" : "normal");
    doc.setFontSize(isTotal ? 9.5 : 8.5);
    doc.text(label, totalsX, y);
    doc.text(value, margin + contentWidth, y, { align: "right" });
    y += isTotal ? 5 : 4.5;
  }
  doc.setDrawColor(0);
  doc.line(totalsX, y - 1, margin + contentWidth, y - 1);

  const words = doc.splitTextToSize(amountInWords(totals.total, totals.currency), contentWidth);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(8);
  for (const line of words) {
    ensure(4.2);
    doc.text(line, margin, y);
    y += 4.2;
  }

  const statusRows = [
    ["Estado de transporte", preview.status.transport_status],
    ["Estado tributario", preview.status.tax_status],
    ["Código SUNAT", preview.status.sunat_code],
    ["Descripción SUNAT", preview.status.sunat_description],
    ["Código CDR", preview.status.cdr_code],
    ["Descripción CDR", preview.status.cdr_description],
    ["Ticket", preview.status.ticket],
  ].filter(([, value]) => value) as Array<[string, string]>;
  if (statusRows.length > 0) {
    drawBlockTitle("Estado SUNAT");
    for (const [label, value] of statusRows) writeField(label, value, 8);
  }

  if (preview.certificate) {
    drawBlockTitle("Certificado digital");
    const certificate = preview.certificate;
    writeField("RUC", certificate.ruc, 7.5);
    writeField("Razón social", certificate.legal_name, 7.5);
    writeField("Subject", certificate.subject, 7.5);
    writeField("Issuer", certificate.issuer, 7.5);
    writeField("Serie", certificate.serial, 7.5);
    writeField("Vigente desde", formatFiscalDate(certificate.not_before), 7.5);
    writeField("Vigente hasta", formatFiscalDate(certificate.not_after), 7.5);
    writeField("Huella SHA-256", certificate.fingerprint_sha256, 7.5);
  }

  doc.setProperties({
    title: `${title} ${document.formatted_number}`,
    subject: "Representación impresa del documento fiscal",
    creator: "LibreFact",
  });
}

export async function downloadFiscalDocumentPdf(
  preview: FiscalDocumentPreview,
): Promise<void> {
  const { jsPDF } = await import("jspdf");
  const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
  buildFiscalDocumentPdf(preview, doc);
  doc.save(fiscalPreviewPdfFilename(preview));
}
