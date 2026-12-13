import { apiRequest } from "@systutor/shell/api/client";

import type {
  ArtifactRead,
  DespatchCreate,
  DespatchFilters,
  DespatchRead,
  GreArtifactKind,
  GrePreviewRead,
  SeriesCreate,
  SeriesRead,
} from "./types";

// The plugin runtime mounts this router below the plugin namespace while the
// backend router itself keeps its `/gre` prefix.
export const GRE_BASE = "/api/v1/plugins/gre/gre";

export const greKeys = {
  config: () => ["gre", "config"] as const,
  series: (environment?: string) => ["gre", "series", environment ?? "all"] as const,
  despatches: (filters: DespatchFilters) => ["gre", "despatches", filters] as const,
  despatch: (id: string) => ["gre", "despatch", id] as const,
  preview: (id: string) => ["gre", "despatch", id, "preview"] as const,
};

export type GreConfig = { environment: string };

export function getGreConfig(): Promise<GreConfig> {
  return apiRequest<GreConfig>(`${GRE_BASE}/config`);
}

function buildQuery(params: Record<string, unknown>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    query.set(key, String(value));
  }
  const qs = query.toString();
  return qs ? `?${qs}` : "";
}

export function listGreSeries(environment?: string): Promise<SeriesRead[]> {
  return apiRequest<SeriesRead[]>(
    `${GRE_BASE}/series${buildQuery({ environment })}`,
  );
}

export function createGreSeries(payload: SeriesCreate): Promise<SeriesRead> {
  return apiRequest<SeriesRead>(`${GRE_BASE}/series`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listDespatches(filters: DespatchFilters = {}): Promise<DespatchRead[]> {
  return apiRequest<DespatchRead[]>(
    `${GRE_BASE}/despatches${buildQuery(filters)}`,
  );
}

export function getDespatch(id: string): Promise<DespatchRead> {
  return apiRequest<DespatchRead>(`${GRE_BASE}/despatches/${encodeURIComponent(id)}`);
}

/** Read-only guide view: persisted document plus its internal snapshot. */
export function getGrePreview(id: string): Promise<GrePreviewRead> {
  return apiRequest<GrePreviewRead>(
    `${GRE_BASE}/despatches/${encodeURIComponent(id)}/preview`,
  );
}

/** Creation always sends `emit: false`; emission is a separate explicit call. */
export function createDespatch(
  payload: DespatchCreate,
  idempotencyKey: string,
): Promise<DespatchRead> {
  return apiRequest<DespatchRead>(`${GRE_BASE}/despatches`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ ...payload, emit: false }),
  });
}

export function emitDespatch(id: string): Promise<DespatchRead> {
  return apiRequest<DespatchRead>(
    `${GRE_BASE}/despatches/${encodeURIComponent(id)}/emit`,
    { method: "POST" },
  );
}

/** Re-sends a rejected or transport-failed GRE with its persisted snapshot. */
export function resendDespatch(id: string): Promise<DespatchRead> {
  return apiRequest<DespatchRead>(
    `${GRE_BASE}/despatches/${encodeURIComponent(id)}/resend`,
    { method: "POST" },
  );
}

/** Consults the existing ticket. Never re-sends the GRE. */
export function reconcileDespatch(id: string): Promise<DespatchRead> {
  return apiRequest<DespatchRead>(
    `${GRE_BASE}/despatches/${encodeURIComponent(id)}/reconcile`,
    { method: "POST" },
  );
}

export function downloadGreArtifact(
  id: string,
  kind: GreArtifactKind,
): Promise<ArtifactRead> {
  return apiRequest<ArtifactRead>(
    `${GRE_BASE}/despatches/${encodeURIComponent(id)}/artifacts/${kind}`,
  );
}
