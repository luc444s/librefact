import type { jsPDF as JsPdfDocument } from "jspdf";

import type {
  GreDespatchItem,
  GreDirection,
  GreDriver,
  GreGuideSnapshot,
  GreParty,
  GrePreviewRead,
  GreRelatedDocument,
  GreVehicle,
} from "./types";
import {
  documentStatusLabel,
  taxStatusLabel,
  transportStatusLabel,
} from "./form/display";

function escapeHtml(value: unknown): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function text(value: unknown, fallback = "—"): string {
  const raw = String(value ?? "").trim();
  return raw ? raw : fallback;
}

function formatGuideDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

function formatNumber(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toLocaleString("es-PE", { maximumFractionDigits: 4 });
}

function safeFileName(value: string): string {
  return value.replace(/[\\/:*?"<>|]/g, "-").replace(/\s+/g, "-");
}

export function greGuideTitle(documentType: string | null | undefined): string {
  return documentType === "31"
    ? "GUÍA DE REMISIÓN TRANSPORTISTA ELECTRÓNICA"
    : "GUÍA DE REMISIÓN REMITENTE ELECTRÓNICA";
}

export function greGuidePdfFilename(preview: GrePreviewRead): string {
  const series = preview.document.series || preview.guide.series || "GRE";
  const number = preview.document.number ?? preview.guide.number ?? "";
  return safeFileName(`GUIA-${series}-${number}.pdf`);
}

function partyLine(party: GreParty | null | undefined): string {
  if (!party) return "—";
  return `${text(party.doc_type, "")} ${text(party.doc_number, "")} · ${text(party.name)}`.trim();
}

function directionLine(direction: GreDirection | null | undefined): string {
  if (!direction) return "—";
  return [direction.ubigeo, direction.address].filter((part) => Boolean(part)).join(" · ") || "—";
}

function vehicleLine(vehicle: GreVehicle | null | undefined): string {
  if (!vehicle) return "—";
  const parts = [`Placa ${text(vehicle.plate)}`];
  if (vehicle.circulation) parts.push(`Cert. circulación ${vehicle.circulation}`);
  if (vehicle.authorization) parts.push(`Autorización ${vehicle.authorization}`);
  return parts.join(" · ");
}

function driverLine(driver: GreDriver | null | undefined): string {
  if (!driver) return "—";
  return [
    `${text(driver.first_name, "")} ${text(driver.family_name, "")}`.trim(),
    `Doc. ${text(driver.doc_type, "")} ${text(driver.doc_number, "")}`,
    `Licencia ${text(driver.license, "")}`,
  ]
    .filter((part) => part.trim().length > 0)
    .join(" · ");
}

function relatedDocumentLine(document: GreRelatedDocument): string {
  return [
    `${text(document.type, "")} ${text(document.number, "")}`.trim(),
    document.type_description,
    document.issuer_ruc,
  ]
    .filter((part) => Boolean(part))
    .join(" · ");
}

type SnapshotRow = [string, string];

function partyRows(guide: GreGuideSnapshot): SnapshotRow[] {
  const rows: SnapshotRow[] = [["Destinatario", partyLine(guide.recipient)]];
  if (guide.sender) rows.push(["Remitente", partyLine(guide.sender)]);
  if (guide.subcontractor) rows.push(["Subcontratador", partyLine(guide.subcontractor)]);
  if (guide.payer) rows.push(["Pagador del flete", partyLine(guide.payer)]);
  return rows;
}

function transferRows(guide: GreGuideSnapshot): SnapshotRow[] {
  const shipment = guide.shipment;
  if (!shipment) return [];
  const rows: SnapshotRow[] = [
    ["Código de traslado", text(shipment.transfer_code)],
    ["Modalidad de traslado", text(shipment.transfer_mode)],
    ["Fecha de traslado", formatGuideDate(shipment.transfer_date)],
    [
      "Peso total",
      `${formatNumber(shipment.weight_total)} ${text(shipment.weight_unit, "")}`.trim(),
    ],
    ["Punto de partida", directionLine(shipment.departure)],
    ["Punto de llegada", directionLine(shipment.arrival)],
  ];
  if (shipment.packages !== null && shipment.packages !== undefined) {
    rows.push(["Bultos", formatNumber(shipment.packages)]);
  }
  if (shipment.description) rows.push(["Motivo / descripción", shipment.description]);
  if (shipment.delivery_date) {
    rows.push(["Fecha de entrega", formatGuideDate(shipment.delivery_date)]);
  }
  if (shipment.indicators?.length) {
    rows.push(["Indicadores", shipment.indicators.join(", ")]);
  }
  return rows;
}

function vehicleRows(guide: GreGuideSnapshot): SnapshotRow[] {
  const rows: SnapshotRow[] = [];
  if (guide.vehicle) rows.push(["Vehículo principal", vehicleLine(guide.vehicle)]);
  (guide.secondary_vehicles ?? []).forEach((vehicle, index) => {
    rows.push([`Vehículo secundario ${index + 1}`, vehicleLine(vehicle)]);
  });
  return rows;
}

function driverRows(guide: GreGuideSnapshot): SnapshotRow[] {
  const rows: SnapshotRow[] = [];
  if (guide.driver) rows.push(["Conductor principal", driverLine(guide.driver)]);
  (guide.secondary_drivers ?? []).forEach((driver, index) => {
    rows.push([`Conductor secundario ${index + 1}`, driverLine(driver)]);
  });
  return rows;
}

function relatedRows(guide: GreGuideSnapshot): SnapshotRow[] {
  return (guide.related_documents ?? []).map((document, index) => [
    `Documento relacionado ${index + 1}`,
    relatedDocumentLine(document),
  ]);
}

function statusRows(preview: GrePreviewRead): SnapshotRow[] {
  const { document } = preview;
  const rows: SnapshotRow[] = [
    ["Estado del documento", documentStatusLabel(document.doc_status)],
    ["Estado de transporte", transportStatusLabel(document.transport_status)],
    ["Estado tributario", taxStatusLabel(document.tax_status)],
  ];
  if (document.ticket) rows.push(["Ticket SUNAT", document.ticket]);
  if (document.cdr_code) rows.push(["Código CDR", document.cdr_code]);
  if (document.cdr_description) rows.push(["Descripción CDR", document.cdr_description]);
  return rows;
}

function renderDataGrid(rows: SnapshotRow[]): string {
  if (rows.length === 0) return "";
  return `<dl class="data-grid">${rows
    .map(
      ([label, value]) =>
        `<div${value.length > 60 ? ' class="wide"' : ""}><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`,
    )
    .join("")}</dl>`;
}

function renderSection(title: string, rows: SnapshotRow[]): string {
  if (rows.length === 0) return "";
  return `<section class="block"><h2>${escapeHtml(title)}</h2>${renderDataGrid(rows)}</section>`;
}

function renderItems(items: GreDespatchItem[] | undefined): string {
  if (!items || items.length === 0) return "";
  const rows = items
    .map(
      (item, index) => `<tr>
        <td class="center">${index + 1}</td>
        <td>${escapeHtml(text(item.code))}</td>
        <td>${escapeHtml(text(item.description))}</td>
        <td class="right">${escapeHtml(formatNumber(item.quantity))}</td>
        <td class="center">${escapeHtml(text(item.unit))}</td>
        <td>${escapeHtml(text(item.sunat_code))}</td>
      </tr>`,
    )
    .join("");
  return `<section class="block">
    <h2>Bienes transportados</h2>
    <table class="items">
      <thead>
        <tr>
          <th>#</th>
          <th>Código</th>
          <th>Descripción</th>
          <th class="right">Cantidad</th>
          <th>Unidad</th>
          <th>Código SUNAT</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  </section>`;
}

export function buildGreGuideHtml(preview: GrePreviewRead): string {
  const { document, guide } = preview;
  const title = greGuideTitle(document.document_type || guide.document_type);
  const identity = `${document.series || guide.series || ""}-${document.number ?? guide.number ?? ""}`;
  const issuerName = guide.issuer_name || "Emisor";
  const issuerRuc = guide.issuer_ruc || document.issuer_ruc;
  return `<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="color-scheme" content="light">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(`${title} ${identity}`)}</title>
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
    .sheet { width: 100%; max-width: 960px; margin: 0 auto; padding: 28px; }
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
    .fiscal-box { flex: 0 1 300px; border: 2px solid #000000; padding: 12px; text-align: center; }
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
    dd { margin: 0; color: #000000; overflow-wrap: anywhere; }
    table { width: 100%; border-collapse: collapse; }
    .items th, .items td { border: 1px solid #999999; padding: 6px; vertical-align: top; }
    .items th { background: #f2f2f2; color: #000000; font-size: 10px; text-transform: uppercase; }
    .right { text-align: right; }
    .center { text-align: center; }
    .note { margin-top: 16px; border: 1px solid #999999; padding: 8px; }
    @media print {
      body { margin: 0; }
      .sheet { max-width: none; padding: 0; }
    }
  </style>
</head>
<body>
  <main class="sheet">
    <header class="top">
      <div class="issuer">
        <h1>${escapeHtml(issuerName)}</h1>
        <p>RUC: ${escapeHtml(text(issuerRuc))}</p>
        <p>Ambiente: ${escapeHtml(text(document.environment || guide.environment))}</p>
      </div>
      <div class="fiscal-box">
        <p class="doc-kind">${escapeHtml(title)}</p>
        <p class="doc-number">${escapeHtml(identity)}</p>
        <p class="meta">Fecha de emisión: ${escapeHtml(formatGuideDate(guide.issue_date))}</p>
        <p class="meta">Tipo: ${escapeHtml(text(document.document_type || guide.document_type))}</p>
      </div>
    </header>

    ${renderSection("Participantes", partyRows(guide))}
    ${renderSection("Datos del traslado", transferRows(guide))}
    ${renderSection("Vehículos", vehicleRows(guide))}
    ${renderSection("Conductores", driverRows(guide))}
    ${renderItems(guide.items)}
    ${renderSection("Documentos relacionados", relatedRows(guide))}
    ${renderSection("Estado SUNAT", statusRows(preview))}
    ${guide.note ? `<section class="block"><h2>Nota</h2><p>${escapeHtml(guide.note)}</p></section>` : ""}
    ${guide.annotation ? `<section class="block"><h2>Anotación</h2><p>${escapeHtml(guide.annotation)}</p></section>` : ""}
  </main>
</body>
</html>`;
}

export function buildGreGuidePdf(preview: GrePreviewRead, doc: JsPdfDocument): void {
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 12;
  const contentWidth = pageWidth - margin * 2;
  const { document, guide } = preview;
  const title = greGuideTitle(document.document_type || guide.document_type);
  const identity = `${document.series || guide.series || ""}-${document.number ?? guide.number ?? ""}`;
  let y = 16;

  const ensure = (height: number) => {
    if (y + height > pageHeight - margin - 8) {
      doc.addPage();
      y = 16;
    }
  };

  const writeField = (label: string, value: string, size = 8.5) => {
    const lines = doc.splitTextToSize(`${label}: ${value || "—"}`, contentWidth);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(size);
    for (const line of lines) {
      ensure(4.2);
      doc.text(line, margin, y);
      y += 4.2;
    }
  };

  const drawBlockTitle = (value: string) => {
    ensure(8);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8.5);
    doc.text(value.toUpperCase(), margin, y);
    y += 2;
    doc.setDrawColor(140);
    doc.setLineWidth(0.25);
    doc.line(margin, y, margin + contentWidth, y);
    y += 4;
  };

  const writeSection = (heading: string, rows: SnapshotRow[]) => {
    if (rows.length === 0) return;
    drawBlockTitle(heading);
    for (const [label, value] of rows) writeField(label, value);
  };

  doc.setFont("helvetica", "bold");
  doc.setFontSize(13);
  doc.text(title, margin, y);
  y += 6;
  doc.setFontSize(10);
  doc.text(identity, margin, y);
  y += 4.5;
  doc.setFont("helvetica", "normal");
  doc.setFontSize(8.5);
  doc.text(`Fecha de emisión: ${formatGuideDate(guide.issue_date)}`, margin, y);
  y += 4.2;
  doc.text(`Ambiente: ${text(document.environment || guide.environment)}`, margin, y);
  y += 4.2;
  doc.text(`Emisor: ${text(guide.issuer_name)} · RUC ${text(guide.issuer_ruc || document.issuer_ruc)}`, margin, y);
  y += 6;
  doc.setDrawColor(0);
  doc.setLineWidth(0.4);
  doc.line(margin, y, margin + contentWidth, y);
  y += 5;

  writeSection("Participantes", partyRows(guide));
  writeSection("Datos del traslado", transferRows(guide));
  writeSection("Vehículos", vehicleRows(guide));
  writeSection("Conductores", driverRows(guide));

  if (guide.items && guide.items.length > 0) {
    drawBlockTitle("Bienes transportados");
    const columns = [
      { label: "#", x: 0, width: 8, align: "center" as const },
      { label: "Código", x: 8, width: 24, align: "left" as const },
      { label: "Descripción", x: 32, width: 74, align: "left" as const },
      { label: "Cant.", x: 106, width: 18, align: "right" as const },
      { label: "Unidad", x: 124, width: 20, align: "center" as const },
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
        const x =
          margin +
          column.x +
          (column.align === "right"
            ? column.width
            : column.align === "center"
              ? column.width / 2
              : 0);
        doc.text(column.label, x, rowY + 4.3, { align: column.align });
      }
      y += 7;
    };

    drawItemsHeader();
    guide.items.forEach((item, index) => {
      const descriptionLines: string[] = doc.splitTextToSize(item.description || "", 72);
      const rowHeight = Math.max(6, descriptionLines.length * 3.4 + 2.5);
      const beforePage = doc.getNumberOfPages();
      ensure(rowHeight);
      if (doc.getNumberOfPages() !== beforePage) drawItemsHeader();
      const rowY = y;
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.2);
      doc.text(String(index + 1), margin + 4, rowY + 4, { align: "center" });
      doc.text(text(item.code), margin + 8, rowY + 4);
      descriptionLines.forEach((line, lineIndex) => {
        doc.text(line, margin + 32, rowY + 4 + lineIndex * 3.4);
      });
      doc.text(formatNumber(item.quantity), margin + 106 + 18, rowY + 4, { align: "right" });
      doc.text(text(item.unit), margin + 124 + 10, rowY + 4, { align: "center" });
      doc.setDrawColor(170);
      doc.line(margin, rowY + rowHeight, margin + contentWidth, rowY + rowHeight);
      y += rowHeight;
    });
    y += 3;
  }

  writeSection("Documentos relacionados", relatedRows(guide));
  writeSection("Estado SUNAT", statusRows(preview));

  if (guide.note) {
    drawBlockTitle("Nota");
    writeField("Nota", guide.note);
  }
  if (guide.annotation) {
    drawBlockTitle("Anotación");
    writeField("Anotación", guide.annotation);
  }

  doc.setProperties({
    title: `${title} ${identity}`,
    subject: "Representación impresa de la guía de remisión",
    creator: "LibreFact",
  });
}

export async function downloadGreGuidePdf(preview: GrePreviewRead): Promise<void> {
  const { jsPDF } = await import("jspdf");
  const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
  buildGreGuidePdf(preview, doc);
  doc.save(greGuidePdfFilename(preview));
}
