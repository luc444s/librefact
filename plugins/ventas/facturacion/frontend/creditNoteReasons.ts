import type { CreditNoteCreatePayload, CreditNoteReasonCode } from "./api";

export type CreditNoteReason = {
  code: CreditNoteReasonCode;
  label: string;
  mechanism: string;
  hint: string;
};

export const CREDIT_NOTE_REASONS: CreditNoteReason[] = [
  { code: "01", label: "01 · Anulación de la operación", mechanism: "FULL_REVERSAL", hint: "Anula el saldo total pendiente." },
  { code: "02", label: "02 · Anulación por error en el RUC", mechanism: "FULL_REVERSAL", hint: "Anula el saldo total pendiente." },
  {
    code: "03",
    label: "03 · Corrección por error en la descripción",
    mechanism: "DESCRIPTIVE",
    hint: "Corrige textos sin modificar base, IGV ni total.",
  },
  {
    code: "04",
    label: "04 · Descuento global",
    mechanism: "GLOBAL_AMOUNT",
    hint: "Indica un monto con IGV o un porcentaje sobre el valor de venta.",
  },
  { code: "05", label: "05 · Descuento por ítem", mechanism: "LINE_AMOUNT", hint: "Cada monto de línea incluye IGV." },
  { code: "06", label: "06 · Devolución total", mechanism: "FULL_RETURN", hint: "Devuelve todas las cantidades pendientes." },
  { code: "07", label: "07 · Devolución parcial", mechanism: "PARTIAL_RETURN", hint: "Devuelve cantidades parciales por línea." },
  { code: "09", label: "09 · Disminución en el valor", mechanism: "VALUE_DECREASE", hint: "Disminuye el valor con un monto total con IGV." },
  {
    code: "13",
    label: "13 · Condiciones de pago",
    mechanism: "PAYMENT_TERMS",
    hint: "Solo facturas a crédito con cuotas. No cambia el total.",
  },
];

export function creditNoteReason(code: string): CreditNoteReason | undefined {
  return CREDIT_NOTE_REASONS.find((reason) => reason.code === code);
}

export type CreditNoteFormValues = {
  affectedDocumentId: string;
  series: string;
  reasonCode: CreditNoteReasonCode;
  reason: string;
  amount: string;
  percentage: string;
  lineAmounts: Record<string, string>;
  lineQuantities: Record<string, string>;
  descriptions: Record<string, string>;
  installments: Array<{ number: number; amount: string; due_date: string }>;
};

export function buildCreditNotePayload(values: CreditNoteFormValues): CreditNoteCreatePayload {
  const payload: CreditNoteCreatePayload = {
    affected_document_id: values.affectedDocumentId,
    series: values.series,
    reason_code: values.reasonCode,
    reason: values.reason.trim(),
  };
  const reason = creditNoteReason(values.reasonCode);
  if (!reason) return payload;

  if (reason.mechanism === "GLOBAL_AMOUNT") {
    if (values.amount.trim()) payload.amount = values.amount.trim();
    else if (values.percentage.trim()) payload.percentage = values.percentage.trim();
  }
  if (reason.mechanism === "VALUE_DECREASE" && values.amount.trim()) {
    payload.amount = values.amount.trim();
  }
  if (reason.mechanism === "LINE_AMOUNT") {
    const lines = Object.entries(values.lineAmounts)
      .filter(([, amount]) => amount.trim())
      .map(([source_item_id, amount]) => ({ source_item_id, amount: amount.trim() }));
    if (lines.length > 0) payload.lines = lines;
  }
  if (reason.mechanism === "PARTIAL_RETURN") {
    const lines = Object.entries(values.lineQuantities)
      .filter(([, quantity]) => quantity.trim())
      .map(([source_item_id, quantity]) => ({ source_item_id, quantity: quantity.trim() }));
    if (lines.length > 0) payload.lines = lines;
  }
  if (reason.mechanism === "FULL_RETURN") {
    payload.lines = Object.keys(values.lineQuantities)
      .filter((source_item_id) => values.lineQuantities[source_item_id] !== "0")
      .map((source_item_id) => ({
        source_item_id,
        quantity: values.lineQuantities[source_item_id] || "1",
      }));
  }
  if (reason.mechanism === "DESCRIPTIVE") {
    const corrections = Object.entries(values.descriptions)
      .filter(([, description]) => description.trim())
      .map(([source_item_id, description]) => ({ source_item_id, description: description.trim() }));
    if (corrections.length > 0) payload.description_corrections = corrections;
  }
  if (reason.mechanism === "PAYMENT_TERMS") {
    const installments = values.installments
      .filter((row) => row.amount.trim() && row.due_date.trim())
      .map((row, index) => ({
        number: index + 1,
        amount: row.amount.trim(),
        due_date: row.due_date.trim(),
      }));
    if (installments.length > 0) payload.payment_terms = { installments };
  }
  return payload;
}

export function validateCreditNotePayload(
  values: CreditNoteFormValues,
  options: { hasCreditTerms: boolean },
): string | null {
  const reason = creditNoteReason(values.reasonCode);
  if (!reason) return "Selecciona un motivo de Catálogo 09.";
  if (values.reason.trim().length < 3) return "El sustento debe tener al menos 3 caracteres.";
  if (!values.series) return "Selecciona una serie de nota de crédito activa.";

  const payload = buildCreditNotePayload(values);
  switch (reason.mechanism) {
    case "GLOBAL_AMOUNT":
      if (!payload.amount && !payload.percentage) return "Ingresa un monto o un porcentaje.";
      if (payload.amount && payload.percentage) return "Usa monto o porcentaje, no ambos.";
      break;
    case "VALUE_DECREASE":
      if (!payload.amount) return "Ingresa el monto de la disminución.";
      break;
    case "LINE_AMOUNT":
      if (!payload.lines) return "Ingresa al menos un monto por línea.";
      break;
    case "PARTIAL_RETURN":
      if (!payload.lines) return "Ingresa al menos una cantidad a devolver.";
      break;
    case "FULL_RETURN":
      if (!payload.lines || payload.lines.length === 0) return "No hay cantidades pendientes para devolver.";
      break;
    case "DESCRIPTIVE":
      if (!payload.description_corrections) return "Ingresa al menos una descripción corregida.";
      break;
    case "PAYMENT_TERMS":
      if (!options.hasCreditTerms) return "La factura original no modela crédito con cuotas.";
      if (!payload.payment_terms) return "Ingresa al menos una cuota con importe y fecha.";
      break;
    default:
      break;
  }
  return null;
}
