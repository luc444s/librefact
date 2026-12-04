import type { CreditNoteBalance } from "./api";

export function creditNoteStatusLabel(status: string): string {
  return (
    {
      PENDING: "Pendiente",
      SENDING: "Enviando",
      SENT: "Enviado",
      TIMEOUT: "Timeout",
      RECONCILING: "Conciliando",
      DELIVERED: "Entregado",
      TRANSPORT_ERROR: "Error de envío",
      UNKNOWN: "Incierto",
      ACCEPTED: "Aceptado",
      ACCEPTED_WITH_OBSERVATIONS: "Aceptado con observaciones",
      REJECTED: "Rechazado",
    }[status] ?? status
  );
}

export function canIssueCreditNote(balance: CreditNoteBalance | undefined, seriesCount: number): boolean {
  return Boolean(balance && balance.remaining > 0 && seriesCount > 0);
}

export function availableCreditNoteSeries<T extends { document_type: string; is_active: boolean }>(series: T[]): T[] {
  return series.filter((item) => item.document_type === "NOTA_CREDITO" && item.is_active);
}
