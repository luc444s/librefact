import { apiRequest } from "@systutor/shell/api/client";

export type NubefactDocument = {
  id: string;
  operation: string;
  document_type: string;
  series: string;
  number: number;
  environment: string;
  status: string;
  cdr_code: string | null;
  cdr_description: string | null;
  total: number | string | null;
  currency: string;
  client_name: string;
  client_document: string;
  issue_date: string | null;
  anulado: boolean;
  created_at: string;
  updated_at: string;
};

export async function listNubefactDocuments(): Promise<NubefactDocument[]> {
  return apiRequest("/api/v1/plugins/nubefact_compat/documents");
}
