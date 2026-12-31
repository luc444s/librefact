import { apiRequest } from "@systutor/shell/api/client";
import type { FiscalPublicLinks } from "./fiscalPublicLinks";

function buildQuery(params: Record<string, unknown>) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    query.set(key, String(value));
  }
  const qs = query.toString();
  return qs ? `?${qs}` : "";
}

export type FiscalEmissionStatus = "PENDING" | "SENDING" | "ACCEPTED" | "REJECTED" | "ERROR" | "UNKNOWN";

export type FiscalEmission = {
  id: string;
  order_id: string;
  document_type: string;
  document_series: string;
  document_number: number;
  status: FiscalEmissionStatus;
  environment: string | null;
  total?: number;
  sunat_code: string | null;
  sunat_description: string | null;
  sunat_notes: string | null;
  sunat_error_code: string | null;
  sunat_error_message: string | null;
  xml_filename: string | null;
  xml_signed_hash: string | null;
  cdr_zip_path: string | null;
  cdr_zip_hash: string | null;
  cdr_zip_size: number | null;
  cdr_response_code: string | null;
  cdr_description: string | null;
  attempt_count: number;
  last_attempt_at: string | null;
  created_at: string;
  updated_at: string;
  public_links?: FiscalPublicLinks | null;
};

export type EmissionZipDownload = {
  filename: string;
  mime_type: "application/zip";
  content_base64: string;
};

export type FiscalEmissionPage = {
  items: FiscalEmission[];
  total: number;
  limit: number;
  offset: number;
};

export type FiscalPreviewKind = "invoice" | "credit_note" | "debit_note" | "annulment";

export type FiscalPreviewDocument = {
  series: string;
  number: number;
  formatted_number: string;
  document_type: string;
  issue_date: string | null;
  currency: string;
  environment: string | null;
};

export type FiscalPreviewIssuer = {
  ruc: string | null;
  legal_name: string | null;
  address: string | null;
};

export type FiscalPreviewCustomer = {
  document_type: string | null;
  document_number: string | null;
  legal_name: string | null;
  address: string | null;
};

export type FiscalPreviewItem = {
  line: number;
  description: string;
  quantity: number;
  unit_value: number;
  subtotal: number;
  igv: number;
  total: number;
  tax_rate: number;
  tax_affectation_code: string;
};

export type FiscalPreviewTotals = {
  taxable: number;
  igv: number;
  total: number;
  discount: number;
  currency: string;
};

export type FiscalPreviewReference = {
  document_type: string | null;
  series: string | null;
  number: number | null;
  formatted_number: string | null;
  reason_code: string | null;
  reason: string | null;
};

export type FiscalPreviewStatus = {
  transport_status: string | null;
  tax_status: string | null;
  sunat_code: string | null;
  sunat_description: string | null;
  cdr_code: string | null;
  cdr_description: string | null;
  ticket: string | null;
};

export type FiscalPreviewCertificate = {
  ruc: string | null;
  legal_name: string | null;
  subject: string | null;
  issuer: string | null;
  serial: string | null;
  not_before: string | null;
  not_after: string | null;
  fingerprint_sha256: string | null;
};

export type FiscalPreviewAnnulment = {
  id: string;
  identifier: string;
  communication_type: string;
  generation_date: string | null;
  sequence: number;
  reason_code: string | null;
  reason: string | null;
  tax_status: string | null;
  transport_status: string | null;
};

export type FiscalPreviewQr = {
  payload: string;
  png_base64: string;
};

export type FiscalDocumentPreview = {
  kind: FiscalPreviewKind;
  document: FiscalPreviewDocument;
  issuer: FiscalPreviewIssuer;
  customer: FiscalPreviewCustomer;
  items: FiscalPreviewItem[];
  totals: FiscalPreviewTotals;
  reference: FiscalPreviewReference | null;
  status: FiscalPreviewStatus;
  certificate: FiscalPreviewCertificate | null;
  annulment: FiscalPreviewAnnulment | null;
  qr: FiscalPreviewQr | null;
};

export type CreditNoteReasonCode = "01" | "02" | "03" | "04" | "05" | "06" | "07" | "09" | "13";

export type CreditNote = {
  id: string;
  affected_emission_id: string;
  environment: "BETA" | "PRODUCTION" | string;
  document_type: "07";
  series: string;
  number: number;
  currency: string;
  reason_code: CreditNoteReasonCode | string;
  reason: string;
  total: number;
  mechanism: string | null;
  catalog_version: string | null;
  monetary_effect: number | null;
  taxable_effect: number | null;
  igv_effect: number | null;
  transport_status: string;
  tax_status: string;
  cdr_code: string | null;
  xml_hash: string | null;
  pdf_hash: string | null;
  cdr_hash: string | null;
  has_xml: boolean;
  has_pdf: boolean;
  has_cdr: boolean;
  created_at: string;
};

export type CreditNoteArtifactDownload = {
  filename: string;
  mime_type: string;
  content_base64: string;
};
export type DebitNoteReasonCode = "01" | "02" | "03";
export type DebitNote = { id:string; affected_document_id:string; environment:string; document_type:"08"; series:string; number:number; currency:string; reason_code:DebitNoteReasonCode; reason:string; affected_series:string; affected_number:number; total:number; taxable:number; igv:number; mechanism:string; catalog_version:string; transport_status:string; tax_status:string; cdr_code:string|null; xml_hash:string|null; pdf_hash:string|null; cdr_hash:string|null; has_xml:boolean; has_pdf:boolean; has_cdr:boolean; created_at:string };
export type DebitNoteCreatePayload={affected_document_id:string;series:string;reason_code:DebitNoteReasonCode;reason:string;amount?:string;lines?:Array<{source_item_id:string;amount:string}>};
export type DebitNoteContext={affected_document_id:string;document_type:string;document_series:string;document_number:number;currency:string;totals:{taxable:number;igv:number;total:number};lines:Array<{source_item_id:string;line_number:number;description:string;total:number;tax_rate:number;tax_affectation_code:string}>};

const EMISSIONS_BASE = "/api/v1/plugins/ventas/emissions";
const ORDERS_BASE = "/api/v1/plugins/ventas/orders";
const FISCAL_BASE = "/api/v1/plugins/ventas/fiscal";
const ANNULMENTS_BASE = "/api/v1/plugins/fiscal_annulments/fiscal/annulments";

export type FiscalAnnulment = {
  id: string;
  original_document_id: string;
  communication_type: "RA" | "RC";
  identifier: string;
  transport_status: string;
  tax_status: string;
  ticket: string | null;
  cdr_code: string | null;
  created_at: string;
};

export function createFiscalAnnulment(
  originalDocumentId: string,
  reason: string,
  idempotencyKey: string,
) {
  return apiRequest<FiscalAnnulment>(ANNULMENTS_BASE, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ original_document_id: originalDocumentId, reason }),
  });
}

export function getFiscalAnnulment(id: string) {
  return apiRequest<FiscalAnnulment>(`${ANNULMENTS_BASE}/${id}`);
}

export function getFiscalAnnulmentByOriginal(originalDocumentId: string) {
  return apiRequest<FiscalAnnulment | null>(
    `${ANNULMENTS_BASE}/by-original/${originalDocumentId}`,
  );
}

export function listFiscalAnnulments() {
  return apiRequest<FiscalAnnulment[]>(ANNULMENTS_BASE);
}


export function reconcileFiscalAnnulment(id: string) {
  return apiRequest<FiscalAnnulment>(`${ANNULMENTS_BASE}/${id}/reconcile`, {
    method: "POST",
  });
}

export type CreditNoteBalanceLine = {
  source_item_id: string;
  line_number: number;
  description: string;
  quantity: number;
  unit_value: number;
  subtotal: number;
  igv: number;
  total: number;
  tax_rate: number;
  tax_affectation_code: string;
  quantity_returned: number;
  quantity_remaining: number;
  amount_adjusted: number;
  amount_remaining: number;
};

export type CreditNoteBalance = {
  affected_document_id: string;
  document_type: string;
  document_series: string;
  document_number: number;
  currency: string;
  total: number;
  taxable: number;
  igv: number;
  annulled: number;
  annulled_taxable: number;
  annulled_igv: number;
  remaining: number;
  remaining_taxable: number;
  remaining_igv: number;
  has_credit_terms: boolean;
  credit_terms: Array<{ number?: number; amount?: string; due_date?: string }>;
  lines: CreditNoteBalanceLine[];
};

export type CreditNoteCreatePayload = {
  affected_document_id: string;
  series: string;
  reason_code: CreditNoteReasonCode;
  reason: string;
  amount?: string;
  percentage?: string;
  lines?: Array<{ source_item_id: string; quantity?: string; amount?: string }>;
  description_corrections?: Array<{ source_item_id: string; description: string }>;
  payment_terms?: {
    installments: Array<{ number: number; amount: string; due_date: string }>;
  };
};

export function getCreditNoteBalance(emissionId: string) {
  return apiRequest<CreditNoteBalance>(`${FISCAL_BASE}/credit-notes/balance/${emissionId}`);
}

export function listCreditNotes(params: Record<string, unknown> = {}) {
  return apiRequest<CreditNote[]>(`${FISCAL_BASE}/credit-notes${buildQuery(params)}`);
}

export function getCreditNote(noteId: string) {
  return apiRequest<CreditNote>(`${FISCAL_BASE}/notes/${noteId}`);
}

export function createCreditNote(payload: CreditNoteCreatePayload, idempotencyKey: string) {
  return apiRequest<CreditNote>(`${FISCAL_BASE}/credit-notes`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });
}

export function downloadCreditNoteArtifact(noteId: string, kind: "xml" | "pdf" | "cdr") {
  return apiRequest<CreditNoteArtifactDownload>(`${FISCAL_BASE}/notes/${noteId}/artifacts/${kind}`);
}

export function repairCreditNoteArtifacts(noteId: string) {
  return apiRequest<CreditNote>(`${FISCAL_BASE}/notes/${noteId}/repair-artifacts`, { method: "POST" });
}

export function reconcileCreditNote(noteId: string) {
  return apiRequest<CreditNote>(`${FISCAL_BASE}/notes/${noteId}/reconcile`, { method: "POST" });
}
export function getDebitNoteContext(id:string){return apiRequest<DebitNoteContext>(`${FISCAL_BASE}/debit-notes/context/${id}`);}
export function listDebitNotes(affectedDocumentId?:string){return apiRequest<DebitNote[]>(`${FISCAL_BASE}/debit-notes${affectedDocumentId?`?affected_document_id=${encodeURIComponent(affectedDocumentId)}`:""}`);}
export function createDebitNote(payload:DebitNoteCreatePayload,key:string){return apiRequest<DebitNote>(`${FISCAL_BASE}/debit-notes`,{method:"POST",headers:{"Idempotency-Key":key},body:JSON.stringify(payload)});}
export function downloadDebitNoteArtifact(id:string,kind:"xml"|"pdf"|"cdr"){return apiRequest<CreditNoteArtifactDownload>(`${FISCAL_BASE}/debit-notes/${id}/artifacts/${kind}`);}
export function reconcileDebitNote(id:string){return apiRequest<DebitNote>(`${FISCAL_BASE}/debit-notes/${id}/reconcile`,{method:"POST"});}
export function repairDebitNoteArtifacts(id:string){return apiRequest<DebitNote>(`${FISCAL_BASE}/debit-notes/${id}/repair-artifacts`,{method:"POST"});}

export function listEmissions(params: Record<string, unknown> = {}) {
  return apiRequest<FiscalEmissionPage>(`${EMISSIONS_BASE}${buildQuery(params)}`);
}

export function getEmission(id: string) {
  return apiRequest<FiscalEmission>(`${EMISSIONS_BASE}/${id}`);
}

export async function purgeBetaEmission(id: string): Promise<void> {
  await apiRequest<void>(`${EMISSIONS_BASE}/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export function getEmissionPreview(id: string) {
  return apiRequest<FiscalDocumentPreview>(
    `${EMISSIONS_BASE}/${encodeURIComponent(id)}/preview`,
  );
}

export function getCreditNotePreview(noteId: string) {
  return apiRequest<FiscalDocumentPreview>(
    `${FISCAL_BASE}/notes/${encodeURIComponent(noteId)}/preview`,
  );
}

export function getDebitNotePreview(noteId: string) {
  return apiRequest<FiscalDocumentPreview>(
    `${FISCAL_BASE}/debit-notes/${encodeURIComponent(noteId)}/preview`,
  );
}

export function getFiscalAnnulmentPreview(annulmentId: string) {
  return apiRequest<FiscalDocumentPreview>(
    `${ANNULMENTS_BASE}/${encodeURIComponent(annulmentId)}/preview`,
  );
}

export function downloadEmissionZip(id: string) {
  return apiRequest<EmissionZipDownload>(`${EMISSIONS_BASE}/${id}/zip`);
}

export function emitSunatOrder(orderId: string) {
  return apiRequest<FiscalEmission>(`${ORDERS_BASE}/${orderId}/emit-sunat`, {
    method: "POST",
  });
}

export function retryEmission(emissionId: string) {
  return apiRequest<FiscalEmission>(`${EMISSIONS_BASE}/${emissionId}/retry`, {
    method: "POST",
  });
}

export function listOrderEmissions(orderId: string, params: Record<string, unknown> = {}) {
  return apiRequest<FiscalEmissionPage>(`${ORDERS_BASE}/${orderId}/emissions${buildQuery(params)}`);
}
