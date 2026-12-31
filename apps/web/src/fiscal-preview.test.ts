import { describe, expect, it } from "vitest";
import { jsPDF } from "jspdf";

import {
  amountInWords,
  buildFiscalDocumentHtml,
  buildFiscalDocumentPdf,
  fiscalPreviewPdfFilename,
  formatFiscalDate,
} from "../../../plugins/ventas/facturacion/frontend/fiscalDocumentPreview";
import type { FiscalDocumentPreview } from "../../../plugins/ventas/facturacion/frontend/api";

function preview(overrides: Partial<FiscalDocumentPreview> = {}): FiscalDocumentPreview {
  return {
    kind: "invoice",
    document: {
      series: "F001",
      number: 20,
      formatted_number: "F001-00000020",
      document_type: "FACTURA",
      issue_date: "2026-12-04",
      currency: "PEN",
      environment: "BETA",
    },
    issuer: {
      ruc: "10180103126",
      legal_name: "ARMAS QUEZADA TITO MILTON",
      address: "AV. SIEMPRE VIVA 123, LIMA",
    },
    customer: {
      document_type: "6",
      document_number: "20123456789",
      legal_name: "CLIENTE BETA PRUEBA",
      address: "CALLE CLIENTE 456",
    },
    items: [
      {
        line: 1,
        description: "PRUEBA 0073 DOMINIO FISCAL",
        quantity: 1,
        unit_value: 1,
        subtotal: 1,
        igv: 0.18,
        total: 1.18,
        tax_rate: 18,
        tax_affectation_code: "10",
      },
    ],
    totals: {
      taxable: 1,
      igv: 0.18,
      total: 1.18,
      discount: 0,
      currency: "PEN",
    },
    reference: null,
    status: {
      transport_status: "ACCEPTED",
      tax_status: "ACCEPTED",
      sunat_code: "0",
      sunat_description: "Aceptado",
      cdr_code: "0",
      cdr_description: "Aceptado",
      ticket: null,
    },
    certificate: null,
    annulment: null,
    qr: null,
    ...overrides,
  };
}

const QR_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg==";
const QR_PAYLOAD =
  "10180103126|01|F001|00000020|1.18|0.18|04/12/2026|6|20123456789|AbCdEf==|";

describe("fiscal document HTML", () => {
  it("is an autonomous light document without scripts or external resources", () => {
    const html = buildFiscalDocumentHtml(preview());
    const lower = html.toLowerCase();

    expect(html.startsWith("<!doctype html>")).toBe(true);
    expect(html).toContain('lang="es"');
    expect(html).toContain('meta charset="utf-8"');
    expect(html).toContain("color-scheme: light");
    expect(html).toContain("#ffffff");
    expect(html).toContain("#000000");
    expect(lower).not.toContain("<script");
    expect(lower).not.toContain("http://");
    expect(lower).not.toContain("https://");
    expect(lower).not.toContain("qr");
    expect(lower).not.toContain("<img");
    expect(html).toContain("ARMAS QUEZADA TITO MILTON");
    expect(html).toContain("CLIENTE BETA PRUEBA");
    expect(html).toContain("PRUEBA 0073 DOMINIO FISCAL");
    expect(html).toContain("FACTURA ELECTRÓNICA");
    expect(html).toContain("04/12/2026");
    expect(html).toContain("S/ 1.18");
    expect(html).toContain("SON: UNO CON 18/100 SOLES");
  });

  it("escapes every dynamic text", () => {
    const html = buildFiscalDocumentHtml(
      preview({
        customer: {
          document_type: "6",
          document_number: "1",
          legal_name: "<script>alert('x')</script>",
          address: '"><img src=x>',
        },
      }),
    );

    expect(html).not.toContain("<script>alert");
    expect(html).not.toContain("<img src=x>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("&quot;&gt;&lt;img");
  });

  it("renders a credit note title and the modified document", () => {
    const html = buildFiscalDocumentHtml(
      preview({
        kind: "credit_note",
        document: {
          ...preview().document,
          series: "FC01",
          number: 3,
          formatted_number: "FC01-00000003",
          document_type: "NOTA_CREDITO",
        },
        reference: {
          document_type: "01",
          series: "F001",
          number: 20,
          formatted_number: "F001-00000020",
          reason_code: "01",
          reason: "ANULACION DE LA OPERACION",
        },
      }),
    );

    expect(html).toContain("NOTA DE CRÉDITO ELECTRÓNICA");
    expect(html).toContain("Documento que modifica");
    expect(html).toContain("F001-00000020");
    expect(html).toContain("ANULACION DE LA OPERACION");
  });

  it("renders an annulment as a constancia, not an invoice", () => {
    const html = buildFiscalDocumentHtml(
      preview({
        kind: "annulment",
        items: [],
        annulment: {
          id: "annulment-1",
          identifier: "RA-20261204-003",
          communication_type: "RA",
          generation_date: "2026-12-04",
          sequence: 3,
          reason_code: "01",
          reason: "ERROR EN LA EMISION",
          tax_status: "ACCEPTED",
          transport_status: "SENT",
        },
        reference: {
          document_type: "01",
          series: "F001",
          number: 20,
          formatted_number: "F001-00000020",
          reason_code: "01",
          reason: "ERROR EN LA EMISION",
        },
      }),
    );

    expect(html).toContain("CONSTANCIA DE ANULACIÓN");
    expect(html).toContain("RA-20261204-003");
    expect(html).toContain("Comunicación de anulación");
    expect(html).toContain("Documento original");
    expect(html).not.toContain("COMPROBANTE ELECTRÓNICO");
  });

  it("builds a real PDF document from the fiscal preview", () => {
    const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
    buildFiscalDocumentPdf(preview(), doc);
    const bytes = new Uint8Array(doc.output("arraybuffer"));
    const signature = new TextDecoder().decode(bytes.slice(0, 5));

    expect(signature).toBe("%PDF-");
    expect(bytes.length).toBeGreaterThan(1000);
    expect(doc.getNumberOfPages()).toBeGreaterThanOrEqual(1);
    expect(doc.internal.pageSize.getWidth()).toBeCloseTo(210, 1);
    expect(doc.internal.pageSize.getHeight()).toBeCloseTo(297, 1);
  });

  it("omits technical blocks from the printed representation", () => {
    const html = buildFiscalDocumentHtml(
      preview({
        certificate: {
          ruc: "20999999999",
          legal_name: "CERT LEGAL NAME",
          subject: "CN=CERT SUBJECT",
          issuer: "CERT ISSUER",
          serial: "CERT-SERIAL",
          not_before: "2026-01-01T00:00:00+00:00",
          not_after: "2027-01-01T00:00:00+00:00",
          fingerprint_sha256: "f".repeat(64),
        },
      }),
    );

    for (const forbidden of [
      "Ambiente:",
      "Estado SUNAT",
      "Estado de transporte",
      "Estado tributario",
      "Código CDR",
      "Descripción CDR",
      "Certificado digital",
      "Subject",
      "Issuer",
      "Vigente desde",
      "Vigente hasta",
      "Huella SHA-256",
      "CERT LEGAL NAME",
    ]) {
      expect(html).not.toContain(forbidden);
    }
    expect(html).toContain("ARMAS QUEZADA TITO MILTON");
    expect(html).toContain("RUC: 10180103126");
    expect(html).toContain("CLIENTE BETA PRUEBA");
    expect(html).toContain("Razón social");

    const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
    buildFiscalDocumentPdf(preview(), doc);
    const pdf = doc.output();
    for (const forbidden of [
      "Ambiente:",
      "Estado SUNAT",
      "Estado de transporte",
      "Estado tributario",
      "Certificado digital",
      "Subject",
      "Vigente desde",
      "Huella SHA-256",
    ]) {
      expect(pdf).not.toContain(forbidden);
    }
  });

  it("renders the QR image and payload when available in HTML and PDF", () => {
    const withQr = preview({
      qr: { payload: QR_PAYLOAD, png_base64: QR_PNG_BASE64 },
    });
    const html = buildFiscalDocumentHtml(withQr);
    expect(html).toContain("Código QR");
    expect(html).toContain(`data:image/png;base64,${QR_PNG_BASE64}`);
    expect(html).toContain(QR_PAYLOAD);

    const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
    const calls: unknown[][] = [];
    const original = doc.addImage.bind(doc);
    doc.addImage = ((...args: unknown[]) => {
      calls.push(args);
      return (original as (...values: unknown[]) => unknown)(...args);
    }) as typeof doc.addImage;
    buildFiscalDocumentPdf(withQr, doc);
    expect(calls.length).toBe(1);
    expect(calls[0][0]).toBe(`data:image/png;base64,${QR_PNG_BASE64}`);
  });

  it("does not render a fake QR when qr is null", () => {
    const html = buildFiscalDocumentHtml(preview({ qr: null }));
    expect(html).not.toContain("data:image/png;base64,");
    expect(html).not.toContain("Código QR");
    expect(html.toLowerCase()).not.toContain("<img");

    const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
    let added = false;
    doc.addImage = (() => {
      added = true;
      return doc;
    }) as typeof doc.addImage;
    buildFiscalDocumentPdf(preview({ qr: null }), doc);
    expect(added).toBe(false);
  });

  it("names downloads by document kind without unsafe characters", () => {
    expect(fiscalPreviewPdfFilename(preview())).toBe("F001-00000020.pdf");
    expect(
      fiscalPreviewPdfFilename(
        preview({
          kind: "credit_note",
          document: { ...preview().document, formatted_number: "FC01-00000003" },
        }),
      ),
    ).toBe("NOTA-CREDITO-FC01-00000003.pdf");
    expect(
      fiscalPreviewPdfFilename(
        preview({
          kind: "debit_note",
          document: { ...preview().document, formatted_number: "FD01-00000004" },
        }),
      ),
    ).toBe("NOTA-DEBITO-FD01-00000004.pdf");
    expect(
      fiscalPreviewPdfFilename(
        preview({
          kind: "annulment",
          annulment: {
            id: "a",
            identifier: "RA-20261204-003",
            communication_type: "RA",
            generation_date: null,
            sequence: 3,
            reason_code: "01",
            reason: null,
            tax_status: "ACCEPTED",
            transport_status: "SENT",
          },
        }),
      ),
    ).toBe("RA-20261204-003.pdf");
  });

  it("formats fiscal dates as d/m/Y", () => {
    expect(formatFiscalDate("2026-12-04")).toBe("04/12/2026");
    expect(formatFiscalDate("2026-12-04T10:00:00+00:00")).toBe("04/12/2026");
    expect(formatFiscalDate(null)).toBe("—");
  });

  it("falls back to a readable amount when words are not possible", () => {
    expect(amountInWords(1.18, "PEN")).toContain("SON:");
    expect(amountInWords(1.18, "PEN")).toContain("SOLES");
    expect(amountInWords(Number.NaN, "PEN")).toContain("S/ 0.00");
  });
});
