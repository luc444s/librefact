import type { SalesOrder } from "../types";
import type {
  CreditNote,
  DebitNote,
  FiscalEmission,
  FiscalAnnulment,
} from "../../facturacion/frontend/api";
import type { DespatchRead } from "../../../gre/frontend/types";
import type { NubefactDocument } from "../../../nubefact_compat/frontend/api";

export type UnifiedTab =
  | "todos"
  | "ventas"
  | "facturacion"
  | "guias"
  | "boletas"
  | "facturas"
  | "notas-venta"
  | "notas-credito"
  | "notas-debito";
export type UnifiedPhaseTab = "ventas" | "facturacion" | "guias";
export type UnifiedDocTab = UnifiedPhaseTab;
export type UnifiedSource = "sale" | "fiscal" | "gre" | "external";
export type StatusTone = "muted" | "info" | "success" | "warning" | "danger" | "neutral";

export type FiscalNoteRef =
  | { kind: "credit"; note: CreditNote }
  | { kind: "debit"; note: DebitNote };

export type UnifiedDoc = {
  id: string;
  source: UnifiedSource;
  tab: UnifiedDocTab;
  documentType: string;
  label: string;
  party: string;
  total: number;
  currency: string;
  statusLabel: string;
  statusTone: StatusTone;
  updatedAt: string;
  order?: SalesOrder;
  emission?: FiscalEmission;
  despatch?: DespatchRead;
  note?: FiscalNoteRef;
  external?: NubefactDocument;
};

export const UNIFIED_TABS: Array<{ value: UnifiedTab; label: string }> = [
  { value: "facturas", label: "Facturas" },
  { value: "boletas", label: "Boletas" },
  { value: "notas-venta", label: "Notas de venta" },
  { value: "notas-credito", label: "Notas de crédito" },
  { value: "notas-debito", label: "Notas de débito" },
  { value: "guias", label: "Guías" },
];

const ORDER_STATUS: Record<string, { label: string; tone: StatusTone }> = {
  DRAFT: { label: "Borrador", tone: "muted" },
  CONFIRMED: { label: "Confirmado", tone: "info" },
  PARTIAL: { label: "Parcial", tone: "warning" },
  DISPATCHED: { label: "Despachado", tone: "success" },
  CLOSED: { label: "Cerrado", tone: "neutral" },
  CANCELLED: { label: "Cancelado", tone: "danger" },
};

const EMISSION_STATUS: Record<string, { label: string; tone: StatusTone }> = {
  PENDING: { label: "Pendiente", tone: "warning" },
  SENDING: { label: "Enviando", tone: "info" },
  ACCEPTED: { label: "Aceptada", tone: "success" },
  ACCEPTED_WITH_OBSERVATIONS: { label: "Con observaciones", tone: "warning" },
  REJECTED: { label: "Rechazada", tone: "danger" },
  ERROR: { label: "Error", tone: "danger" },
  UNKNOWN: { label: "Incierto", tone: "warning" },
  OBSERVED: { label: "Con observaciones", tone: "warning" },
};

const OBSERVATION_LABELS = new Set([
  "Con observaciones",
  "Rechazada",
  "Rechazado",
  "Error",
  "Incierto",
]);

const DOCUMENT_TYPE_LABEL: Record<string, string> = {
  NOTA_VENTA: "NV",
  FACTURA: "Factura",
  BOLETA: "Boleta",
};

const EXTERNAL_DOCUMENT_LABEL: Record<string, string> = {
  "01": "Factura",
  "03": "Boleta",
  "07": "07",
  "08": "08",
};

function emissionStatus(status: string): { label: string; tone: StatusTone } {
  return EMISSION_STATUS[status] ?? { label: status || "Desconocido", tone: "neutral" };
}

function orderStatus(order: SalesOrder, latestEmission: FiscalEmission | null | undefined) {
  const base = ORDER_STATUS[order.status] ?? {
    label: order.status || "Desconocido",
    tone: "neutral" as StatusTone,
  };

  if (
    order.document_type !== "NOTA_VENTA" &&
    !latestEmission &&
    order.status !== "CANCELLED" &&
    order.status !== "CLOSED"
  ) {
    return { label: "Por emitir", tone: "warning" as StatusTone };
  }

  return base;
}

function greStatus(despatch: DespatchRead): { label: string; tone: StatusTone } {
  if (despatch.tax_status === "ACCEPTED") {
    return { label: "Aceptada", tone: "success" };
  }
  if (despatch.tax_status === "ACCEPTED_WITH_OBSERVATIONS") {
    return { label: "Con observaciones", tone: "warning" };
  }
  if (despatch.tax_status === "REJECTED") {
    return { label: "Rechazada", tone: "danger" };
  }
  if (despatch.tax_status === "UNKNOWN") {
    return { label: "Incierto", tone: "warning" };
  }
  if (["TIMEOUT", "RECONCILING", "TRANSPORT_ERROR"].includes(despatch.transport_status)) {
    return { label: "En revisión", tone: "warning" };
  }
  if (despatch.transport_status === "SENT" || despatch.transport_status === "DELIVERED") {
    return { label: "Enviada", tone: "info" };
  }
  if (despatch.transport_status === "SENDING") {
    return { label: "Enviando", tone: "info" };
  }
  if (despatch.doc_status === "DRAFT") {
    return { label: "Borrador", tone: "muted" };
  }

  return { label: despatch.doc_status || "Desconocido", tone: "neutral" };
}

function orderParty(order: SalesOrder): string {
  return order.customer?.name ?? order.customer_name ?? "Sin cliente";
}

function orderLabel(order: SalesOrder): string {
  if (order.document_full_number) {
    return order.document_full_number;
  }
  return `${DOCUMENT_TYPE_LABEL[order.document_type] ?? order.document_type} · S/N`;
}

function emissionLabel(emission: FiscalEmission): string {
  return `${emission.document_series}-${emission.document_number}`;
}

function noteLabel(note: FiscalNoteRef): string {
  return `${note.note.series}-${note.note.number}`;
}

function noteStatus(note: FiscalNoteRef): { label: string; tone: StatusTone } {
  return emissionStatus(note.note.tax_status);
}

function noteTotal(note: FiscalNoteRef): number {
  return note.kind === "credit" ? -Math.abs(note.note.total) : note.note.total;
}

export function indexLatestEmissionsByOrder(
  emissions: FiscalEmission[],
): Map<string, FiscalEmission> {
  const latest = new Map<string, FiscalEmission>();

  for (const emission of emissions) {
    const current = latest.get(emission.order_id);
    if (!current || Date.parse(emission.created_at) >= Date.parse(current.created_at)) {
      latest.set(emission.order_id, emission);
    }
  }

  return latest;
}

export function indexEmissionsById(emissions: FiscalEmission[]): Map<string, FiscalEmission> {
  return new Map(emissions.map((emission) => [emission.id, emission]));
}

export function deriveOrderTab(
  order: SalesOrder,
  latestEmission?: FiscalEmission | null,
): UnifiedDocTab {
  if (order.document_type === "NOTA_VENTA") {
    return "ventas";
  }

  return latestEmission ? "facturacion" : "ventas";
}

export type NormalizeUnifiedFeedInput = {
  orders: SalesOrder[];
  emissions: FiscalEmission[];
  despatches: DespatchRead[];
  creditNotes: CreditNote[];
  debitNotes: DebitNote[];
  annulments?: FiscalAnnulment[];
  externalDocuments?: NubefactDocument[];
};

export function normalizeUnifiedFeed({
  orders,
  emissions,
  despatches,
  creditNotes,
  debitNotes,
  annulments = [],
  externalDocuments = [],
}: NormalizeUnifiedFeedInput): UnifiedDoc[] {
  const latestByOrder = indexLatestEmissionsByOrder(emissions);
  const emissionsById = indexEmissionsById(emissions);
  const ordersById = new Map(orders.map((order) => [order.id, order]));
  const docs: UnifiedDoc[] = [];
  const annulmentsByOriginal = new Map<string, FiscalAnnulment>();
  for (const annulment of annulments) {
    const current = annulmentsByOriginal.get(annulment.original_document_id);
    if (!current) {
      annulmentsByOriginal.set(annulment.original_document_id, annulment);
      continue;
    }
    const priority = (status: string) =>
      status === "ACCEPTED" || status === "ACCEPTED_WITH_OBSERVATIONS"
        ? 3
        : status === "PENDING"
          ? 2
          : 1;
    const nextPriority = priority(annulment.tax_status);
    const currentPriority = priority(current.tax_status);
    if (
      nextPriority > currentPriority ||
      (nextPriority === currentPriority &&
        Date.parse(annulment.created_at) > Date.parse(current.created_at))
    ) {
      annulmentsByOriginal.set(annulment.original_document_id, annulment);
    }
  }

  for (const order of orders) {
    const latestEmission = latestByOrder.get(order.id) ?? null;
    const tab = deriveOrderTab(order, latestEmission);
    const annulment = latestEmission ? annulmentsByOriginal.get(latestEmission.id) : undefined;
    const status = annulment && (annulment.tax_status === "ACCEPTED" || annulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS")
      ? { label: "Anulada", tone: "danger" as const }
      : annulment?.tax_status === "UNKNOWN"
        ? { label: "Anulación incierta", tone: "danger" as const }
        : annulment?.tax_status === "REJECTED"
          ? { label: "Anulación rechazada", tone: "danger" as const }
        : annulment?.tax_status === "PENDING"
        ? { label: "Anulación pendiente", tone: "warning" as const }
        :
      tab === "facturacion" && latestEmission
        ? emissionStatus(latestEmission.status)
        : orderStatus(order, latestEmission);

    docs.push({
      id: `order:${order.id}`,
      source: "sale",
      tab,
      documentType: DOCUMENT_TYPE_LABEL[order.document_type] ?? order.document_type,
      label: orderLabel(order),
      party: orderParty(order),
      total:
        tab === "facturacion" && latestEmission
          ? Number(latestEmission.total ?? 0) || Number(order.total_amount ?? 0)
          : Number(order.total_amount ?? 0),
      currency: "PEN",
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: tab === "facturacion" && latestEmission ? latestEmission.updated_at : order.updated_at,
      order,
      emission: latestEmission ?? undefined,
    });
  }

  // Emissions whose order was not returned by the orders page would otherwise
  // disappear from the unified flow. Add the most recent one per order.
  for (const emission of latestByOrder.values()) {
    if (ordersById.has(emission.order_id)) {
      continue;
    }

    const annulment = annulmentsByOriginal.get(emission.id);
    const status = annulment && (annulment.tax_status === "ACCEPTED" || annulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS")
      ? { label: "Anulada", tone: "danger" as const }
      : annulment?.tax_status === "UNKNOWN"
        ? { label: "Anulación incierta", tone: "danger" as const }
        : annulment?.tax_status === "REJECTED"
          ? { label: "Anulación rechazada", tone: "danger" as const }
        : annulment?.tax_status === "PENDING"
        ? { label: "Anulación pendiente", tone: "warning" as const }
        : emissionStatus(emission.status);
    docs.push({
      id: `emission:${emission.id}`,
      source: "fiscal",
      tab: "facturacion",
      documentType: DOCUMENT_TYPE_LABEL[emission.document_type] ?? emission.document_type,
      label: emissionLabel(emission),
      party: emission.order_id.slice(0, 8),
      total: Number(emission.total ?? 0),
      currency: "PEN",
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: emission.updated_at,
      emission,
    });
  }

  for (const creditNote of creditNotes) {
    const note: FiscalNoteRef = { kind: "credit", note: creditNote };
    const affected = emissionsById.get(creditNote.affected_emission_id);
    const status = noteStatus(note);
    docs.push({
      id: `credit:${creditNote.id}`,
      source: "fiscal",
      tab: "facturacion",
      documentType: "07",
      label: noteLabel(note),
      party: affected ? `Afecta ${emissionLabel(affected)}` : "Afecta comprobante",
      total: noteTotal(note),
      currency: creditNote.currency,
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: creditNote.created_at,
      note,
      emission: affected,
    });
  }

  for (const debitNote of debitNotes) {
    const note: FiscalNoteRef = { kind: "debit", note: debitNote };
    const affected = emissionsById.get(debitNote.affected_document_id);
    const status = noteStatus(note);
    docs.push({
      id: `debit:${debitNote.id}`,
      source: "fiscal",
      tab: "facturacion",
      documentType: "08",
      label: noteLabel(note),
      party: affected ? `Afecta ${emissionLabel(affected)}` : "Afecta comprobante",
      total: noteTotal(note),
      currency: debitNote.currency,
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: debitNote.created_at,
      note,
      emission: affected,
    });
  }

  for (const despatch of despatches) {
    const status = greStatus(despatch);
    docs.push({
      id: `gre:${despatch.id}`,
      source: "gre",
      tab: "guias",
      documentType: despatch.document_type,
      label: `${despatch.series}-${despatch.number}`,
      party: despatch.issuer_ruc ? `RUC ${despatch.issuer_ruc}` : "Guía de remisión",
      total: 0,
      currency: "PEN",
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: despatch.updated_at,
      despatch,
    });
  }

  for (const external of externalDocuments) {
    const status = external.anulado
      ? { label: "Anulada", tone: "danger" as StatusTone }
      : emissionStatus(external.status);
    docs.push({
      id: `external:${external.id}`,
      source: "external",
      tab: "facturacion",
      documentType:
        EXTERNAL_DOCUMENT_LABEL[external.document_type] ?? external.document_type,
      label: `${external.series}-${external.number}`,
      party: external.client_name || external.client_document || "Cliente",
      total: Number(external.total ?? 0) || 0,
      currency: external.currency || "PEN",
      statusLabel: status.label,
      statusTone: status.tone,
      updatedAt: external.updated_at,
      external,
    });
  }

  return sortByUpdatedAtDesc(docs);
}

export function sortByUpdatedAtDesc(docs: UnifiedDoc[]): UnifiedDoc[] {
  return [...docs].sort((left, right) => {
    const leftTime = Date.parse(left.updatedAt);
    const rightTime = Date.parse(right.updatedAt);
    return (Number.isNaN(rightTime) ? 0 : rightTime) - (Number.isNaN(leftTime) ? 0 : leftTime);
  });
}

export function filterByTab(docs: UnifiedDoc[], tab: UnifiedTab): UnifiedDoc[] {
  if (tab === "todos") return docs;
  if (tab === "boletas") return docs.filter((doc) => doc.documentType === "Boleta");
  if (tab === "facturas") return docs.filter((doc) => doc.documentType === "Factura");
  if (tab === "notas-credito") return docs.filter((doc) => doc.documentType === "07");
  if (tab === "notas-debito") return docs.filter((doc) => doc.documentType === "08");
  if (tab === "notas-venta") return docs.filter((doc) => doc.documentType === "NV");
  return docs.filter((doc) => doc.tab === tab);
}

export function searchTextFor(doc: UnifiedDoc): string {
  const parts = [doc.documentType, doc.label, doc.party, doc.statusLabel];

  if (doc.order) {
    parts.push(
      doc.order.document_full_number ?? "",
      String(doc.order.document_number ?? ""),
      doc.order.customer_document_number ?? "",
    );
  }
  if (doc.emission) {
    parts.push(
      doc.emission.document_series,
      String(doc.emission.document_number),
      doc.emission.document_type,
    );
  }
  if (doc.despatch) {
    parts.push(doc.despatch.series, String(doc.despatch.number));
  }
  if (doc.note) {
    parts.push(doc.note.note.series, String(doc.note.note.number));
  }
  if (doc.external) {
    parts.push(
      doc.external.series,
      String(doc.external.number),
      doc.external.client_document,
      doc.external.cdr_code ?? "",
    );
  }

  return parts.join(" ").toLowerCase();
}

export function searchDocs(docs: UnifiedDoc[], query: string): UnifiedDoc[] {
  const normalized = query.trim().toLowerCase();
  if (!normalized) {
    return docs;
  }

  return docs.filter((doc) => searchTextFor(doc).includes(normalized));
}

function localDateKey(value: string): string | null {
  const time = Date.parse(value);
  if (Number.isNaN(time)) {
    return null;
  }

  const date = new Date(time);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function filterByStatus(docs: UnifiedDoc[], statusLabel: string): UnifiedDoc[] {
  if (!statusLabel) {
    return docs;
  }
  return docs.filter((doc) => doc.statusLabel === statusLabel);
}

export function filterByDateRange(
  docs: UnifiedDoc[],
  from: string,
  to: string,
): UnifiedDoc[] {
  if (!from && !to) {
    return docs;
  }

  return docs.filter((doc) => {
    const key = localDateKey(doc.updatedAt);
    if (!key) {
      return false;
    }
    if (from && key < from) {
      return false;
    }
    if (to && key > to) {
      return false;
    }
    return true;
  });
}

export function statusFiltersFor(
  docs: UnifiedDoc[],
): Array<{ value: string; label: string; count: number }> {
  const counts = new Map<string, number>();
  for (const doc of docs) {
    counts.set(doc.statusLabel, (counts.get(doc.statusLabel) ?? 0) + 1);
  }

  return [...counts.entries()]
    .sort(([left], [right]) => left.localeCompare(right, "es"))
    .map(([label, count]) => ({ value: label, label, count }));
}

export function countByTab(docs: UnifiedDoc[]): Record<UnifiedTab, number> {
  return {
    todos: docs.length,
    ventas: docs.filter((doc) => doc.tab === "ventas").length,
    facturacion: docs.filter((doc) => doc.tab === "facturacion").length,
    guias: docs.filter((doc) => doc.tab === "guias").length,
    boletas: docs.filter((doc) => doc.documentType === "Boleta").length,
    facturas: docs.filter((doc) => doc.documentType === "Factura").length,
    "notas-credito": docs.filter((doc) => doc.documentType === "07").length,
    "notas-debito": docs.filter((doc) => doc.documentType === "08").length,
    "notas-venta": docs.filter((doc) => doc.documentType === "NV").length,
  };
}

export function isPendingIssue(doc: UnifiedDoc): boolean {
  return doc.statusLabel === "Por emitir";
}

export function hasObservations(doc: UnifiedDoc): boolean {
  return OBSERVATION_LABELS.has(doc.statusLabel);
}

export function summarizeFeed(docs: UnifiedDoc[], tab: UnifiedTab) {
  const scoped = filterByTab(docs, tab);
  return {
    documents: scoped.length,
    toIssue: scoped.filter(isPendingIssue).length,
    withObservations: scoped.filter(hasObservations).length,
  };
}

export function formatRelativeTime(value: string, now: number = Date.now()): string {
  const time = Date.parse(value);
  if (Number.isNaN(time)) {
    return "—";
  }

  const diffSeconds = Math.max(0, Math.round((now - time) / 1000));
  if (diffSeconds < 60) return "hace unos segundos";
  const diffMinutes = Math.round(diffSeconds / 60);
  if (diffMinutes < 60) return `hace ${diffMinutes} min`;
  const diffHours = Math.round(diffMinutes / 60);
  if (diffHours < 24) return `hace ${diffHours} h`;
  const diffDays = Math.round(diffHours / 24);
  if (diffDays === 1) return "ayer";
  if (diffDays < 30) return `hace ${diffDays} días`;
  const diffMonths = Math.round(diffDays / 30);
  if (diffMonths < 12) return `hace ${diffMonths} meses`;
  const diffYears = Math.round(diffMonths / 12);
  return `hace ${diffYears} años`;
}

export function formatAmount(currency: string, total: number): string {
  if (!total) {
    return "—";
  }

  const prefix = currency === "PEN" ? "S/" : currency;
  return `${prefix} ${total.toLocaleString("es-PE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}
