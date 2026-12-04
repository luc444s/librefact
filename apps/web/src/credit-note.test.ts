import { describe, expect, it } from "vitest";

import {
  availableCreditNoteSeries,
  canIssueCreditNote,
  creditNoteStatusLabel,
} from "../../../plugins/ventas/facturacion/frontend/creditNoteStatus";
import {
  CREDIT_NOTE_REASONS,
  buildCreditNotePayload,
  creditNoteReason,
  validateCreditNotePayload,
} from "../../../plugins/ventas/facturacion/frontend/creditNoteReasons";

describe("credit-note UI rules", () => {
  it("only allows issuance when there is remaining balance and an active 07 series", () => {
    const balance = {
      affected_document_id: "emission-1",
      document_type: "FACTURA",
      document_series: "F001",
      document_number: 5,
      currency: "PEN",
      total: 118,
      taxable: 100,
      igv: 18,
      annulled: 118,
      annulled_taxable: 100,
      annulled_igv: 18,
      remaining: 0,
      remaining_taxable: 0,
      remaining_igv: 0,
      has_credit_terms: false,
      credit_terms: [],
      lines: [],
    };

    expect(canIssueCreditNote(balance, 1)).toBe(false);
    expect(canIssueCreditNote({ ...balance, annulled: 59, remaining: 59 }, 1)).toBe(true);
    expect(canIssueCreditNote({ ...balance, annulled: 0, remaining: 118 }, 0)).toBe(false);
    expect(canIssueCreditNote(undefined, 1)).toBe(false);
  });

  it("filters series to active NOTA_CREDITO only", () => {
    const series = availableCreditNoteSeries([
      { document_type: "NOTA_CREDITO", is_active: true },
      { document_type: "NOTA_CREDITO", is_active: false },
      { document_type: "FACTURA", is_active: true },
    ]);

    expect(series).toEqual([{ document_type: "NOTA_CREDITO", is_active: true }]);
  });

  it("keeps transport and tax states readable and separate", () => {
    expect(creditNoteStatusLabel("DELIVERED")).toBe("Entregado");
    expect(creditNoteStatusLabel("ACCEPTED_WITH_OBSERVATIONS")).toBe("Aceptado con observaciones");
    expect(creditNoteStatusLabel("UNKNOWN")).toBe("Incierto");
  });
});

describe("credit-note Catálogo 09 form", () => {
  it("lists every implemented reason and maps mechanisms", () => {
    expect(CREDIT_NOTE_REASONS.map((reason) => reason.code)).toEqual([
      "01",
      "02",
      "03",
      "04",
      "05",
      "06",
      "07",
      "09",
      "13",
    ]);
    expect(creditNoteReason("09")?.mechanism).toBe("VALUE_DECREASE");
    expect(creditNoteReason("13")?.mechanism).toBe("PAYMENT_TERMS");
  });

  it("builds mechanism-specific payloads without trusting UI totals", () => {
    const base = {
      affectedDocumentId: "emission-1",
      series: "F001",
      reason: "SUSTENTO",
      amount: "",
      percentage: "",
      lineAmounts: {},
      lineQuantities: {},
      descriptions: {},
      installments: [],
    };

    expect(buildCreditNotePayload({ ...base, reasonCode: "09", amount: "10.00" })).toMatchObject({
      reason_code: "09",
      amount: "10.00",
    });
    expect(
      buildCreditNotePayload({ ...base, reasonCode: "04", percentage: "5" }),
    ).toMatchObject({ reason_code: "04", percentage: "5" });
    expect(
      buildCreditNotePayload({
        ...base,
        reasonCode: "07",
        lineQuantities: { "item-1": "0.5" },
      }).lines,
    ).toEqual([{ source_item_id: "item-1", quantity: "0.5" }]);
    expect(
      buildCreditNotePayload({
        ...base,
        reasonCode: "03",
        descriptions: { "item-1": "Nueva descripcion" },
      }).description_corrections,
    ).toEqual([{ source_item_id: "item-1", description: "Nueva descripcion" }]);
  });

  it("blocks invalid reason forms before calling the backend", () => {
    const values = {
      affectedDocumentId: "emission-1",
      series: "F001",
      reasonCode: "13" as const,
      reason: "CUOTAS",
      amount: "",
      percentage: "",
      lineAmounts: {},
      lineQuantities: {},
      descriptions: {},
      installments: [{ number: 1, amount: "118.00", due_date: "2027-01-15" }],
    };
    expect(validateCreditNotePayload(values, { hasCreditTerms: false })).toContain("crédito");
    expect(validateCreditNotePayload(values, { hasCreditTerms: true })).toBeNull();
  });
});
