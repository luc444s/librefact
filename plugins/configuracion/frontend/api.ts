import { apiRequest } from "@systutor/shell/api/client";

import type {
  CertificateImportPayload,
  CertificateMetadata,
  DocumentSeries,
  DocumentSeriesCreatePayload,
  DocumentSeriesUpdatePayload,
} from "./types";

const CONFIGURACION_BASE = "/api/v1/plugins/configuracion";

export const configuracionKeys = {
  documentSeries: ["configuracion", "document-series"] as const,
  certificate: ["configuracion", "certificate"] as const,
};

export async function listDocumentSeries(): Promise<DocumentSeries[]> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/document-series`);
}

export async function createDocumentSeries(payload: DocumentSeriesCreatePayload): Promise<DocumentSeries> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/document-series`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateDocumentSeries(
  seriesId: string,
  payload: DocumentSeriesUpdatePayload,
): Promise<DocumentSeries> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/document-series/${seriesId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function getCertificate(): Promise<CertificateMetadata | null> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/certificate`);
}

export async function importCertificate(payload: CertificateImportPayload): Promise<CertificateMetadata> {
  const body = new FormData();
  body.append("file", payload.file);
  body.append("password", payload.password);
  body.append("ruc", payload.ruc);
  body.append("sol_user", payload.sol_user);
  body.append("sol_password", payload.sol_password);

  return apiRequest(`${CONFIGURACION_BASE}/billing/certificate`, {
    method: "PUT",
    body,
  });
}

export async function deleteCertificate(): Promise<void> {
  await apiRequest(`${CONFIGURACION_BASE}/billing/certificate`, { method: "DELETE" });
}
