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

export type GreCredentialEnvironment = "BETA" | "PRODUCTION";

export type FiscalEnvironmentEndpoints = {
  emission: string;
  consult: string;
};

export type FiscalEnvironment = {
  environment: GreCredentialEnvironment;
  endpoint: string;
  consult_endpoint: string;
  endpoints: Record<GreCredentialEnvironment, FiscalEnvironmentEndpoints>;
  production_allowed: boolean;
  production_confirmed_at: string | null;
  certificate_configured: boolean;
  gre_credentials_configured: boolean;
  updated_at: string;
};

export type GreCredentialMetadata = {
  environment: string;
  ruc: string;
  configured: boolean;
  updated_at: string | null;
};

export type GreCredentialWritePayload = {
  client_id: string;
  client_secret: string;
};

export type GreCredentialVerification = {
  status: "READY" | "NOT_READY";
  code: string;
  environment: string;
  ruc: string;
  expires_at?: string | null;
};

export type NubefactEnvironment = "BETA" | "PRODUCTION";

export type NubefactIntegration = {
  integration_uuid: string;
  issuer_ruc: string;
  environment: NubefactEnvironment;
  enabled: boolean;
  rate_limit_per_minute: number;
  created_at: string;
};

export type NubefactTokenMetadata = {
  token_id: string;
  label: string | null;
  selector: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
};

export type NubefactCredentialState = {
  configured: boolean;
  integration: NubefactIntegration | null;
  tokens: NubefactTokenMetadata[];
  pagination: {
    page: number;
    page_size: number;
    total: number;
    total_pages: number;
  };
};

export type NubefactCredentialCreate = {
  issuer_ruc: string;
  environment: NubefactEnvironment;
  label: string | null;
  rate_limit_per_minute: number;
};

export type NubefactCredentialCreated = {
  integration_uuid: string;
  token: string;
  token_id: string;
};

export type R2ArchiveCounts = {
  pending: number;
  running: number;
  retry_wait: number;
  archived: number;
  failed: number;
  cancelled: number;
  total: number;
};

export type R2ArchiveFailure = {
  id: string;
  entity_type: string;
  entity_id: string;
  artifact_kind: string;
  document_type: string;
  series: string;
  number: number;
  error_code: string | null;
  error_message: string | null;
  updated_at: string | null;
};

export type R2ArchiveStatus = {
  enabled: boolean;
  config_error: boolean;
  public_base_url_configured: boolean;
  counts: R2ArchiveCounts;
  failures: R2ArchiveFailure[];
};

export type R2ConnectionCheckResult = {
  ok: boolean;
  checked_at: string | null;
  latency_ms: number | null;
  error_code: string | null;
  message: string | null;
};

export type R2BackfillStartResult = {
  status: "RUNNING";
};

export type R2BackfillSummary = {
  scanned: number;
  queued: number;
  skipped: number;
};

export type R2BackfillState = "IDLE" | "RUNNING" | "COMPLETED" | "FAILED" | "UNAVAILABLE";

export type R2BackfillStatus = {
  status: R2BackfillState;
  started_at: string | null;
  finished_at: string | null;
  summary: R2BackfillSummary | null;
  error_code: string | null;
  message: string | null;
};

export type R2RetryFailedResult = {
  requeued: number;
};

export type R2PdfSyncResult = {
  scanned: number;
  generated: number;
  queued: number;
  skipped: number;
};
