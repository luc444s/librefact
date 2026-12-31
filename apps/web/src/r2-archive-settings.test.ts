import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  checkR2ArchiveConnection,
  getR2ArchiveBackfillStatus,
  getR2ArchiveStatus,
  retryR2ArchiveFailed,
  startR2ArchiveBackfill,
  syncR2ArchivePdfs,
} from "../../../plugins/configuracion/frontend/api";
import {
  r2ArchiveCounterCards,
  r2BackfillStatusLabel,
  r2BackfillSummaryText,
  r2ConnectionResultText,
  r2PdfSyncSummaryText,
} from "../../../plugins/configuracion/frontend/components/R2ArchiveSettings";
import type { R2ArchiveCounts, R2BackfillStatus } from "../../../plugins/configuracion/frontend/types";

const counts: R2ArchiveCounts = {
  pending: 2,
  running: 1,
  retry_wait: 3,
  archived: 10,
  failed: 4,
  cancelled: 0,
  total: 20,
};

describe("R2 archive presentation helpers", () => {
  it("maps tenant queue counts to the five counter cards", () => {
    expect(r2ArchiveCounterCards(counts)).toEqual([
      { key: "pending", label: "Pendientes", value: 2 },
      { key: "running", label: "En proceso", value: 1 },
      { key: "retry_wait", label: "Reintento", value: 3 },
      { key: "archived", label: "Archivados", value: 10 },
      { key: "failed", label: "Fallidos", value: 4 },
    ]);
  });

  it("labels all backfill states including unavailable", () => {
    expect(r2BackfillStatusLabel("IDLE")).toBe("Sin ejecución");
    expect(r2BackfillStatusLabel("RUNNING")).toBe("Sincronizando…");
    expect(r2BackfillStatusLabel("COMPLETED")).toBe("Completado");
    expect(r2BackfillStatusLabel("FAILED")).toBe("Fallido");
    expect(r2BackfillStatusLabel("UNAVAILABLE")).toBe("Servicio no disponible");
  });

  it("formats connection success latency and sanitized failures", () => {
    expect(
      r2ConnectionResultText({
        ok: true,
        checked_at: "2026-12-30T12:00:00Z",
        latency_ms: 87,
        error_code: null,
        message: null,
      }),
    ).toContain("87 ms");
    const failure = r2ConnectionResultText({
      ok: false,
      checked_at: "2026-12-30T12:00:00Z",
      latency_ms: null,
      error_code: "R2_UNAUTHORIZED",
      message: "Credenciales R2 rechazadas",
    });
    expect(failure).toContain("R2_UNAUTHORIZED");
    expect(failure).toContain("Credenciales R2 rechazadas");
  });

  it("formats backfill summaries only for completed or failed runs", () => {
    const completed: R2BackfillStatus = {
      status: "COMPLETED",
      started_at: "2026-12-30T12:00:00Z",
      finished_at: "2026-12-30T12:00:05Z",
      summary: { scanned: 5, queued: 2, skipped: 3 },
      error_code: null,
      message: null,
    };
    const text = r2BackfillSummaryText(completed);
    expect(text).toContain("Revisados: 5");
    expect(text).toContain("Encolados: 2");
    expect(text).toContain("Omitidos: 3");
    expect(
      r2BackfillSummaryText({
        status: "FAILED",
        started_at: null,
        finished_at: null,
        summary: null,
        error_code: "BACKFILL_FAILED",
        message: "No se pudo completar el backfill",
      }),
    ).toContain("BACKFILL_FAILED");
    expect(r2BackfillSummaryText({ ...completed, status: "RUNNING" })).toBeNull();
  });

  it("formats pdf sync summaries", () => {
    expect(
      r2PdfSyncSummaryText({ scanned: 10, generated: 6, queued: 6, skipped: 2 }),
    ).toBe("Revisados: 10 · PDFs generados: 6 · Encolados: 6 · Omitidos: 2.");
    expect(
      r2PdfSyncSummaryText({ scanned: 3, generated: 3, queued: 3, skipped: 0 }),
    ).toBe("Revisados: 3 · PDFs generados: 3 · Encolados: 3.");
  });
});

describe("R2 archive API client contract", () => {
  let calls: Array<{ url: string; init?: RequestInit }> = [];

  beforeEach(() => {
    calls = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), init });
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses the configuracion R2 archive routes and methods", async () => {
    await getR2ArchiveStatus();
    await checkR2ArchiveConnection();
    await startR2ArchiveBackfill();
    await getR2ArchiveBackfillStatus();
    await retryR2ArchiveFailed();
    await syncR2ArchivePdfs();

    const base = "/api/v1/plugins/configuracion/billing/r2-archive";
    expect(calls[0].url).toContain(`${base}/status`);
    expect(calls[0].init?.method ?? "GET").toBe("GET");
    expect(calls[1].url).toContain(`${base}/check`);
    expect(calls[1].init?.method).toBe("POST");
    expect(calls[2].url).toContain(`${base}/backfill`);
    expect(calls[2].init?.method).toBe("POST");
    expect(calls[3].url).toContain(`${base}/backfill/status`);
    expect(calls[3].init?.method ?? "GET").toBe("GET");
    expect(calls[4].url).toContain(`${base}/retry-failed`);
    expect(calls[4].init?.method).toBe("POST");
    expect(calls[5].url).toContain(`${base}/sync-pdfs`);
    expect(calls[5].init?.method).toBe("POST");
  });
});
