import { apiRequest } from "@systutor/shell/api/client";

import type {
  CertificateImportPayload,
  CertificateMetadata,
  DocumentSeries,
  DocumentSeriesCreatePayload,
  DocumentSeriesUpdatePayload,
  GreCredentialEnvironment,
  GreCredentialMetadata,
  GreCredentialVerification,
  GreCredentialWritePayload,
  FiscalEnvironment,
  NubefactCredentialCreate,
  NubefactCredentialCreated,
  NubefactCredentialState,
} from "./types";

const CONFIGURACION_BASE = "/api/v1/plugins/configuracion";
const NUBEFACT_COMPAT_BASE = "/api/v1/plugins/nubefact_compat/credentials";

export const configuracionKeys = {
  documentSeries: ["configuracion", "document-series"] as const,
  certificate: ["configuracion", "certificate"] as const,
  fiscalEnvironment: ["configuracion", "fiscal-environment"] as const,
  greCredentials: (environment: GreCredentialEnvironment) =>
    ["configuracion", "gre-credentials", environment] as const,
  nubefactCredentials: (page: number) => ["configuracion", "nubefact-compatible", page] as const,
};

export async function getFiscalEnvironment(): Promise<FiscalEnvironment> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/fiscal-environment`);
}

export async function saveFiscalEnvironment(
  environment: "BETA" | "PRODUCTION",
  confirmProduction: boolean,
): Promise<FiscalEnvironment> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/fiscal-environment`, {
    method: "PUT",
    body: JSON.stringify({ environment, confirm_production: confirmProduction }),
  });
}

export async function listDocumentSeries(): Promise<DocumentSeries[]> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/document-series`);
}

export async function getNubefactCredentials(page: number): Promise<NubefactCredentialState> {
  return apiRequest(`${NUBEFACT_COMPAT_BASE}?page=${page}`);
}

export async function createNubefactCredential(
  payload: NubefactCredentialCreate,
): Promise<NubefactCredentialCreated> {
  return apiRequest(NUBEFACT_COMPAT_BASE, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function revokeNubefactCredential(tokenId: string): Promise<void> {
  await apiRequest(`${NUBEFACT_COMPAT_BASE}/${tokenId}`, { method: "DELETE" });
}

export async function deleteNubefactIntegration(): Promise<void> {
  await apiRequest(NUBEFACT_COMPAT_BASE, { method: "DELETE" });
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

export async function getGreCredentials(
  environment: GreCredentialEnvironment,
): Promise<GreCredentialMetadata> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/gre-credentials/${environment}`);
}

export async function saveGreCredentials(
  environment: GreCredentialEnvironment,
  payload: GreCredentialWritePayload,
): Promise<GreCredentialMetadata> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/gre-credentials/${environment}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function deleteGreCredentials(environment: GreCredentialEnvironment): Promise<void> {
  await apiRequest(`${CONFIGURACION_BASE}/billing/gre-credentials/${environment}`, {
    method: "DELETE",
  });
}

export async function verifyGreCredentials(
  environment: GreCredentialEnvironment,
): Promise<GreCredentialVerification> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/gre-credentials/${environment}/verify`, {
    method: "POST",
  });
}
