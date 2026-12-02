export type DocumentType = "FACTURA" | "BOLETA" | "NOTA_VENTA" | "NOTA_CREDITO" | "NOTA_DEBITO";

export type DocumentSeries = {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  document_type: DocumentType;
  series: string;
  initial_number: number;
  next_number: number;
  is_default: boolean;
  is_active: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
};

export type DocumentSeriesCreatePayload = {
  document_type: DocumentType;
  series: string;
  initial_number: number;
  branch_id: string | null;
  is_default: boolean;
  is_active: boolean;
};

export type DocumentSeriesUpdatePayload = {
  branch_id?: string | null;
  is_default?: boolean;
  is_active?: boolean;
};

export type CertificateMetadata = {
  ruc: string;
  subject: string;
  issuer: string;
  serial: string;
  not_before: string;
  not_after: string;
  fingerprint_sha256: string;
  filename: string;
  sol_user: string;
  uploaded_at: string;
};

export type CertificateImportPayload = {
  file: File;
  password: string;
  ruc: string;
  sol_user: string;
  sol_password: string;
};
