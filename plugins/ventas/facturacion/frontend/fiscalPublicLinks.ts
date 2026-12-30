export type FiscalPublicLinks = {
  pdf: string | null;
  xml: string | null;
  cdr: string | null;
};

export type FiscalPublicLinkKind = "pdf" | "xml" | "cdr";

export const FISCAL_PUBLIC_LINK_LABELS: Record<FiscalPublicLinkKind, string> = {
  pdf: "PDF",
  xml: "XML firmado",
  cdr: "CDR",
};

export const FISCAL_PUBLIC_LINK_ORDER: FiscalPublicLinkKind[] = ["pdf", "xml", "cdr"];

export const FISCAL_PUBLIC_LINK_UNAVAILABLE = "No disponible";

export const FISCAL_PUBLIC_LINK_SECURITY_ATTRS = {
  target: "_blank",
  rel: "noopener noreferrer",
} as const;

export type FiscalPublicLinkItem = {
  kind: FiscalPublicLinkKind;
  label: string;
  href: string | null;
  available: boolean;
};

function safePublicHref(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:") return null;
    if (trimmed.toLowerCase().endsWith(".zip")) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

export function publicArtifactLinks(
  links?: Partial<FiscalPublicLinks> | null,
): FiscalPublicLinkItem[] {
  return FISCAL_PUBLIC_LINK_ORDER.map((kind) => {
    const href = safePublicHref(links?.[kind]);
    return {
      kind,
      label: FISCAL_PUBLIC_LINK_LABELS[kind],
      href,
      available: href !== null,
    };
  });
}
