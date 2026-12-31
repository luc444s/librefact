export const FISCAL_LOOKUP_ENDPOINT = "/api/v1/public/fiscal/search";
export const FISCAL_LOOKUP_CONFIG_ENDPOINT = "/api/v1/public/fiscal/config";
export const RECAPTCHA_ACTION = "fiscal_lookup";
export const RECAPTCHA_TOKEN_HEADER = "X-Recaptcha-Token";

export interface FiscalLookupForm {
  ruc: string;
  tipo: string;
  serie: string;
  numero: string;
  total: string;
}

export type FiscalLookupField = keyof FiscalLookupForm;

export type FiscalLookupErrors = Partial<Record<FiscalLookupField, string>>;

export const FISCAL_DOCUMENT_TYPES = [
  { value: "01", label: "Factura" },
  { value: "03", label: "Boleta" },
  { value: "07", label: "Nota de crédito" },
  { value: "08", label: "Nota de débito" },
] as const;

export const FISCAL_LOOKUP_TITLE = "Buscar comprobante";
export const FISCAL_LOOKUP_NOT_FOUND = "Comprobante no encontrado";
export const FISCAL_LOOKUP_GENERIC_ERROR =
  "No se pudo realizar la búsqueda. Intenta nuevamente.";
export const FISCAL_LOOKUP_SECURITY_ERROR =
  "No se pudo completar la verificación de seguridad. Intenta nuevamente.";
export const FISCAL_LOOKUP_UNAVAILABLE = "No disponible";

export const FISCAL_LOOKUP_LABELS = {
  ruc: "RUC del emisor",
  tipo: "Tipo de comprobante",
  serie: "Serie",
  numero: "Número",
  total: "Total",
  submit: "Buscar",
} as const;

export interface FiscalLookupResult {
  document_type: string;
  document_type_label: string;
  series: string;
  number: number;
  total: string;
  pdf_url: string | null;
  xml_url: string | null;
  cdr_url: string | null;
}

export type FiscalDownloadKind = "pdf" | "xml" | "cdr";

export interface FiscalDownloadLink {
  kind: FiscalDownloadKind;
  label: string;
  href: string | null;
  available: boolean;
}

export const FISCAL_DOWNLOAD_LABELS: Record<FiscalDownloadKind, string> = {
  pdf: "Descargar PDF",
  xml: "Descargar XML",
  cdr: "Descargar CDR",
};

export const FISCAL_DOWNLOAD_ORDER: FiscalDownloadKind[] = ["pdf", "xml", "cdr"];

export const FISCAL_DOWNLOAD_LINK_SECURITY_ATTRS = {
  target: "_blank",
  rel: "noopener noreferrer",
} as const;

const RUC_RE = /^\d{11}$/;
const SERIE_RE = /^[A-Z0-9]{4}$/;
const NUMERO_RE = /^\d{1,8}$/;
const TOTAL_RE = /^\d{1,12}(\.\d{1,2})?$/;
const DOCUMENT_TYPE_VALUES = new Set<string>(
  FISCAL_DOCUMENT_TYPES.map((item) => item.value),
);
const PUBLIC_TOKEN_URL_RE = /^\/d\/[0-9a-fA-F]{32}$/;

export function isValidRuc(value: string): boolean {
  return RUC_RE.test(value.trim());
}

export function normalizeSerie(value: string): string {
  return value.trim().toUpperCase();
}

export function validateFiscalLookup(form: FiscalLookupForm): FiscalLookupErrors {
  const errors: FiscalLookupErrors = {};
  const ruc = form.ruc.trim();
  const tipo = form.tipo.trim();
  const serie = normalizeSerie(form.serie);
  const numero = form.numero.trim();
  const total = form.total.trim();

  if (!RUC_RE.test(ruc)) {
    errors.ruc = "El RUC debe tener exactamente 11 dígitos numéricos.";
  }
  if (!DOCUMENT_TYPE_VALUES.has(tipo)) {
    errors.tipo = "Selecciona un tipo de comprobante válido.";
  }
  if (!SERIE_RE.test(serie)) {
    errors.serie = "La serie debe tener 4 caracteres alfanuméricos.";
  }
  if (!NUMERO_RE.test(numero) || Number(numero) <= 0) {
    errors.numero = "El número debe ser un entero positivo de hasta 8 dígitos.";
  }
  if (!TOTAL_RE.test(total) || !(Number(total) > 0)) {
    errors.total = "El total debe ser un decimal positivo con hasta 2 decimales.";
  }
  return errors;
}

export function buildFiscalLookupQuery(form: FiscalLookupForm): string {
  const params = new URLSearchParams({
    ruc: form.ruc.trim(),
    tipo: form.tipo.trim(),
    serie: normalizeSerie(form.serie),
    numero: form.numero.trim(),
    total: form.total.trim(),
  });
  return params.toString();
}

export function buildFiscalLookupUrl(
  form: FiscalLookupForm,
  endpoint: string = FISCAL_LOOKUP_ENDPOINT,
): string {
  return `${endpoint}?${buildFiscalLookupQuery(form)}`;
}

export function isSafePublicArtifactUrl(value: unknown): value is string {
  if (typeof value !== "string" || value.length === 0) {
    return false;
  }
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "https:") {
      return false;
    }
    if (parsed.username || parsed.password) {
      return false;
    }
    if (parsed.search || parsed.hash) {
      return false;
    }
    return PUBLIC_TOKEN_URL_RE.test(parsed.pathname);
  } catch {
    return false;
  }
}

export function fiscalDownloadLinks(
  result: Pick<FiscalLookupResult, "pdf_url" | "xml_url" | "cdr_url"> | null,
): FiscalDownloadLink[] {
  const urls: Record<FiscalDownloadKind, string | null> = {
    pdf: result?.pdf_url ?? null,
    xml: result?.xml_url ?? null,
    cdr: result?.cdr_url ?? null,
  };
  return FISCAL_DOWNLOAD_ORDER.map((kind) => {
    const candidate = urls[kind];
    const href = isSafePublicArtifactUrl(candidate) ? candidate : null;
    return {
      kind,
      label: FISCAL_DOWNLOAD_LABELS[kind],
      href,
      available: href !== null,
    };
  });
}

export interface FiscalLookupConfig {
  recaptcha_site_key: string;
}

export function isValidRecaptchaSiteKey(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^[A-Za-z0-9_-]{10,100}$/.test(value.trim())
  );
}

export function buildFiscalLookupHeaders(
  recaptchaToken: string,
): Record<string, string> {
  return {
    Accept: "application/json",
    [RECAPTCHA_TOKEN_HEADER]: recaptchaToken,
  };
}
