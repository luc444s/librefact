import { useEffect, useState } from "react";

import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";

import {
  checkR2ArchiveConnection,
  configuracionKeys,
  getR2ArchiveBackfillStatus,
  getR2ArchiveStatus,
  retryR2ArchiveFailed,
  startR2ArchiveBackfill,
  syncR2ArchivePdfs,
} from "../api";
import type {
  R2ArchiveCounts,
  R2BackfillState,
  R2BackfillStatus,
  R2ConnectionCheckResult,
  R2PdfSyncResult,
} from "../types";

export const R2_ARCHIVE_COUNTERS: Array<{ key: keyof R2ArchiveCounts; label: string }> = [
  { key: "pending", label: "Pendientes" },
  { key: "running", label: "En proceso" },
  { key: "retry_wait", label: "Reintento" },
  { key: "archived", label: "Archivados" },
  { key: "failed", label: "Fallidos" },
];

export function r2ArchiveCounterCards(
  counts: R2ArchiveCounts,
): Array<{ key: keyof R2ArchiveCounts; label: string; value: number }> {
  return R2_ARCHIVE_COUNTERS.map(({ key, label }) => ({
    key,
    label,
    value: counts[key] ?? 0,
  }));
}

export function r2BackfillStatusLabel(status: R2BackfillState): string {
  switch (status) {
    case "IDLE":
      return "Sin ejecución";
    case "RUNNING":
      return "Sincronizando…";
    case "COMPLETED":
      return "Completado";
    case "FAILED":
      return "Fallido";
    case "UNAVAILABLE":
      return "Servicio no disponible";
  }
}

export function r2ConnectionResultText(result: R2ConnectionCheckResult): string {
  if (result.ok) {
    const latency = result.latency_ms === null ? "" : ` (${result.latency_ms} ms)`;
    return `Conexión correcta con el archivo R2${latency}.`;
  }
  const code = result.error_code ? ` [${result.error_code}]` : "";
  return `No se pudo conectar con el archivo R2${code}: ${result.message ?? "Error desconocido"}.`;
}

export function r2BackfillSummaryText(backfill: R2BackfillStatus): string | null {
  if (backfill.status === "COMPLETED" && backfill.summary) {
    return `Revisados: ${backfill.summary.scanned} · Encolados: ${backfill.summary.queued} · Omitidos: ${backfill.summary.skipped}.`;
  }
  if (backfill.status === "FAILED") {
    const code = backfill.error_code ? ` [${backfill.error_code}]` : "";
    return `La sincronización falló${code}: ${backfill.message ?? "Error desconocido"}.`;
  }
  if (backfill.status === "UNAVAILABLE") {
    return "El servicio de archivo R2 no está disponible.";
  }
  return null;
}

export function r2PdfSyncSummaryText(result: R2PdfSyncResult): string {
  const skipped = result.skipped > 0 ? ` · Omitidos: ${result.skipped}` : "";
  return `Revisados: ${result.scanned} · PDFs generados: ${result.generated} · Encolados: ${result.queued}${skipped}.`;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Error inesperado.";
}

export function R2ArchiveSettings() {
  const queryClient = useQueryClient();
  const canManage = useAuthStore((state) =>
    (state.permissions ?? []).includes("configuracion.r2_archive.manage"),
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [connectionResult, setConnectionResult] = useState<R2ConnectionCheckResult | null>(null);

  const statusQuery = useQuery({
    queryKey: configuracionKeys.r2ArchiveStatus,
    queryFn: getR2ArchiveStatus,
  });

  const backfillQuery = useQuery({
    queryKey: configuracionKeys.r2ArchiveBackfillStatus,
    queryFn: getR2ArchiveBackfillStatus,
    refetchInterval: (query) =>
      query.state.data?.status === "RUNNING" ? 2000 : false,
  });

  const checkMutation = useMutation({
    mutationFn: checkR2ArchiveConnection,
    onSuccess: (result) => {
      setActionError(null);
      setConnectionResult(result);
      setFeedback(null);
    },
    onError: (error) => {
      setActionError(errorMessage(error));
    },
  });

  const backfillMutation = useMutation({
    mutationFn: startR2ArchiveBackfill,
    onSuccess: async () => {
      setActionError(null);
      setFeedback(null);
      await queryClient.invalidateQueries({
        queryKey: configuracionKeys.r2ArchiveBackfillStatus,
      });
    },
    onError: (error) => {
      setActionError(errorMessage(error));
    },
  });

  const pdfSyncMutation = useMutation({
    mutationFn: syncR2ArchivePdfs,
    onSuccess: async (result) => {
      setActionError(null);
      setConnectionResult(null);
      setFeedback(r2PdfSyncSummaryText(result));
      await queryClient.invalidateQueries({
        queryKey: configuracionKeys.r2ArchiveStatus,
      });
    },
    onError: (error) => {
      setActionError(errorMessage(error));
    },
  });

  const retryMutation = useMutation({
    mutationFn: retryR2ArchiveFailed,
    onSuccess: async (result) => {
      setActionError(null);
      setFeedback(`Se reencolaron ${result.requeued} archivos fallidos.`);
      await queryClient.invalidateQueries({
        queryKey: configuracionKeys.r2ArchiveStatus,
      });
    },
    onError: (error) => {
      setActionError(errorMessage(error));
    },
  });

  const status = statusQuery.data;
  const backfill = backfillQuery.data;
  const backfillRunning = backfill?.status === "RUNNING" || backfillMutation.isPending;
  const backfillTerminal = backfill?.status === "COMPLETED" || backfill?.status === "FAILED";

  useEffect(() => {
    if (backfillTerminal) {
      void queryClient.invalidateQueries({ queryKey: configuracionKeys.r2ArchiveStatus });
    }
  }, [backfillTerminal, queryClient]);

  function handleCheck() {
    if (!canManage) {
      return;
    }
    setActionError(null);
    setFeedback(null);
    checkMutation.mutate();
  }

  function handleBackfill() {
    if (!canManage) {
      return;
    }
    setActionError(null);
    setFeedback(null);
    setConnectionResult(null);
    backfillMutation.mutate();
  }

  function handleSyncPdfs() {
    if (!canManage) {
      return;
    }
    setActionError(null);
    setFeedback(null);
    setConnectionResult(null);
    pdfSyncMutation.mutate();
  }

  function handleRetryFailed() {
    if (!canManage) {
      return;
    }
    setActionError(null);
    retryMutation.mutate();
  }

  return (
    <div className="space-y-5">
      {statusQuery.error ? (
        <Alert title="No se pudo cargar el estado del archivo R2">
          {statusQuery.error.message}
        </Alert>
      ) : null}
      {actionError ? <Alert title="Archivo R2">{actionError}</Alert> : null}
      {feedback ? <Alert title="Archivo R2">{feedback}</Alert> : null}
      {status && status.config_error ? (
        <Alert title="Configuración R2 inválida">
          El valor de la bandera de archivo R2 no es válido; el archivo está deshabilitado.
        </Alert>
      ) : null}
      {status && !status.enabled && !status.config_error ? (
        <Alert title="Archivo R2 deshabilitado">
          El archivo externo de comprobantes está deshabilitado en este despliegue.
        </Alert>
      ) : null}
      {status && status.enabled && !status.public_base_url_configured ? (
        <Alert title="URL pública de R2 no configurada">
          Los comprobantes se archivarán, pero no se generarán enlaces públicos hasta configurar
          la URL base pública.
        </Alert>
      ) : null}

      <section className="space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Almacenamiento externo
            </p>
            <h3 className="text-lg font-semibold text-foreground">Archivo R2</h3>
            <p className="max-w-xl text-sm text-muted-foreground">
              Estado de la cola de comprobantes y acciones administrativas del tenant actual.
            </p>
          </div>
          <span
            className={
              status?.enabled
                ? "inline-flex items-center rounded-full border border-success/30 bg-success/10 px-3 py-1 text-xs font-medium text-success"
                : "inline-flex items-center rounded-full border border-border bg-muted px-3 py-1 text-xs font-medium text-muted-foreground"
            }
          >
            {status?.enabled ? "Activo" : "Deshabilitado"}
          </span>
        </div>

        {statusQuery.isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando estado del archivo R2…</p>
        ) : null}

        {status ? (
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {r2ArchiveCounterCards(status.counts).map((card) => (
              <div key={card.key} className="rounded-xl border border-border bg-background p-3">
                <p className="text-xs uppercase text-muted-foreground">{card.label}</p>
                <p className="mt-1 text-2xl font-semibold text-foreground">{card.value}</p>
              </div>
            ))}
          </div>
        ) : null}

        {canManage ? (
          <div className="flex flex-wrap gap-2 border-t border-border pt-4">
            <Button
              type="button"
              variant="secondary"
              disabled={checkMutation.isPending}
              onClick={handleCheck}
            >
              {checkMutation.isPending ? "Probando…" : "Probar conexión"}
            </Button>
            <Button
              type="button"
              disabled={backfillRunning}
              onClick={handleBackfill}
            >
              {backfillRunning ? "Sincronizando…" : "Sincronizar facturas legacy"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={pdfSyncMutation.isPending || !status?.enabled}
              onClick={handleSyncPdfs}
            >
              {pdfSyncMutation.isPending ? "Sincronizando PDFs…" : "Sincronizar PDFs"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={retryMutation.isPending || (status?.counts.failed ?? 0) === 0}
              onClick={handleRetryFailed}
            >
              {retryMutation.isPending ? "Reintentando…" : "Reintentar fallidos"}
            </Button>
          </div>
        ) : (
          <Alert title="Solo lectura">
            Necesitas el permiso para administrar el archivo R2 para probar la conexión,
            sincronizar o reintentar fallidos.
          </Alert>
        )}

        {connectionResult ? (
          <Alert title={connectionResult.ok ? "Conexión correcta" : "Fallo de conexión"}>
            {r2ConnectionResultText(connectionResult)}
          </Alert>
        ) : null}
      </section>

      <section className="space-y-3 rounded-2xl border border-border bg-surface p-5 shadow-sm">
        <h4 className="font-semibold text-foreground">Sincronización de facturas legacy</h4>
        <p className="text-sm text-muted-foreground">
          Estado: <strong>{r2BackfillStatusLabel(backfill?.status ?? "IDLE")}</strong>
        </p>
        {backfill ? r2BackfillSummaryText(backfill) : null}
        {backfill?.status === "RUNNING" ? (
          <p className="text-xs text-muted-foreground">Actualizando cada 2 segundos…</p>
        ) : null}
      </section>

      <section className="space-y-3 rounded-2xl border border-border bg-surface p-5 shadow-sm">
        <h4 className="font-semibold text-foreground">Últimos fallos</h4>
        {status?.failures.length ? (
          <div className="divide-y divide-border text-sm">
            {status.failures.map((failure) => (
              <div key={failure.id} className="flex flex-col gap-1 py-3 sm:flex-row sm:justify-between">
                <div>
                  <p className="font-medium text-foreground">
                    {failure.series}-{failure.number} · {failure.artifact_kind} · {failure.entity_type}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {failure.error_code ?? "Sin código"} · {failure.error_message ?? "Sin mensaje"}
                  </p>
                </div>
                <span className="text-xs text-muted-foreground">
                  {failure.updated_at ? new Date(failure.updated_at).toLocaleString() : "—"}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No hay fallos registrados para este tenant.</p>
        )}
      </section>
    </div>
  );
}
