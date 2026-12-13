import type { DespatchRead, GreArtifactKind } from "../types";
import { isProductionEnvironment } from "./catalogs";

const FINAL_TAX_STATUSES = new Set(["ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"]);

const DOCUMENT_STATUS_LABELS: Record<string, string> = {
  DRAFT: "Borrador",
  ISSUED: "Emitido",
};

const TRANSPORT_STATUS_LABELS: Record<string, string> = {
  PENDING: "Pendiente de envío",
  SENDING: "Enviando",
  SENT: "Enviado a SUNAT",
  TIMEOUT: "Timeout de envío",
  RECONCILING: "Conciliando",
  DELIVERED: "Entregado a SUNAT",
  TRANSPORT_ERROR: "Error de transporte",
};

const TAX_STATUS_LABELS: Record<string, string> = {
  PENDING: "Pendiente",
  ACCEPTED: "Aceptado",
  ACCEPTED_WITH_OBSERVATIONS: "Aceptado con observaciones",
  REJECTED: "Rechazado",
  UNKNOWN: "Incierto",
};

export function documentStatusLabel(status: string): string {
  return DOCUMENT_STATUS_LABELS[status] ?? status;
}

export function transportStatusLabel(status: string): string {
  return TRANSPORT_STATUS_LABELS[status] ?? status;
}

export function taxStatusLabel(status: string): string {
  return TAX_STATUS_LABELS[status] ?? status;
}

export function isFinalTaxStatus(status: string): boolean {
  return FINAL_TAX_STATUSES.has(status);
}

export function documentLabel(document: Pick<DespatchRead, "series" | "number">): string {
  return `${document.series}-${document.number}`;
}

/** Emitir is only offered for a successfully created, still-PENDING draft. */
export function canEmitDocument(document: DespatchRead): boolean {
  return (
    document.doc_status === "DRAFT" &&
    document.transport_status === "PENDING" &&
    !isFinalTaxStatus(document.tax_status) &&
    !isProductionEnvironment(document.environment)
  );
}

/**
 * Reenviar is only offered for a rejected guide delivered to SUNAT or for a
 * guide whose last attempt failed at transport level. Uncertain states stay
 * blocked to avoid duplicates.
 */
export function canResendDocument(document: DespatchRead): boolean {
  return (
    !isProductionEnvironment(document.environment) &&
    ((document.tax_status === "REJECTED" &&
      document.transport_status === "DELIVERED") ||
      document.transport_status === "TRANSPORT_ERROR")
  );
}

/** Reconcile consults the ticket; it never re-sends a GRE. */
export function canReconcileDocument(document: DespatchRead): boolean {
  return (
    Boolean(document.ticket) &&
    !isFinalTaxStatus(document.tax_status) &&
    document.transport_status !== "PENDING"
  );
}

export function availableArtifacts(document: DespatchRead): GreArtifactKind[] {
  const kinds: GreArtifactKind[] = [];
  if (document.has_xml) kinds.push("xml");
  if (document.has_zip) kinds.push("zip");
  if (document.has_cdr) kinds.push("cdr");
  return kinds;
}

export function artifactLabel(kind: GreArtifactKind): string {
  return kind === "xml" ? "XML" : kind === "zip" ? "ZIP" : "CDR";
}

export type GreTimelineEntry = {
  timestamp: string;
  title: string;
  description: string;
};

export function buildTimeline(document: DespatchRead): GreTimelineEntry[] {
  const entries: GreTimelineEntry[] = [
    {
      timestamp: document.created_at,
      title: "Borrador creado",
      description: `Serie ${document.series}-${document.number} reservada por el backend.`,
    },
  ];
  if (document.attempt_count > 0) {
    entries.push({
      timestamp: document.updated_at,
      title: "Intento de emisión",
      description: `Intento ${document.attempt_count}. Transporte: ${transportStatusLabel(
        document.transport_status,
      )}.`,
    });
  }
  if (document.ticket) {
    entries.push({
      timestamp: document.updated_at,
      title: "Ticket SUNAT",
      description: document.ticket,
    });
  }
  if (document.cdr_code) {
    entries.push({
      timestamp: document.updated_at,
      title: `CDR ${document.cdr_code}`,
      description: document.cdr_description ?? "Respuesta SUNAT registrada.",
    });
  }
  return entries;
}
