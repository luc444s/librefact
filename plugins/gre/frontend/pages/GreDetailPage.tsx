import { useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Link, useParams } from "../../../../apps/web/src/lib/router";
import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { Dialog } from "@systutor/shell/ui/dialog";
import { EmptyState } from "@systutor/shell/ui/empty-state";
import { Skeleton } from "@systutor/shell/ui/skeleton";
import { TraceabilityTimeline } from "@systutor/shell/ui/traceability-timeline";

import {
  downloadGreArtifact,
  emitDespatch,
  getDespatch,
  getGrePreview,
  greKeys,
  reconcileDespatch,
  resendDespatch,
} from "../api";
import { saveArtifact } from "../form/artifacts";
import {
  buildGreGuideHtml,
  downloadGreGuidePdf,
} from "../guidePreview";
import {
  artifactLabel,
  availableArtifacts,
  buildTimeline,
  canEmitDocument,
  canReconcileDocument,
  canResendDocument,
  documentLabel,
  transportStatusLabel,
} from "../form/display";
import { environmentLabel, isProductionEnvironment } from "../form/catalogs";
import { DespatchStatuses } from "../components/StatusBadges";
import type { DespatchRead, GreArtifactKind } from "../types";

const EMPTY_PERMISSIONS: string[] = [];

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-PE", { dateStyle: "short", timeStyle: "medium" });
}

function HashRow({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="space-y-0.5">
      <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="break-all font-mono text-xs text-foreground">{value ?? "—"}</p>
    </div>
  );
}

export function GreDetailPage({
  documentId,
  embedded = false,
}: {
  documentId?: string;
  embedded?: boolean;
} = {}) {
  const params = useParams();
  const id = documentId ?? params.id ?? "";
  const queryClient = useQueryClient();
  const permissions = useAuthStore((state) => state.permissions ?? EMPTY_PERMISSIONS);
  const canManage = permissions.includes("gre.despatch.manage");
  const [actionError, setActionError] = useState<string | null>(null);
  const [emissionAttempted, setEmissionAttempted] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [pdfPending, setPdfPending] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  const containerClassName = embedded ? "space-y-4" : "space-y-4 p-4 sm:p-6";

  const documentQuery = useQuery({
    queryKey: greKeys.despatch(id),
    queryFn: () => getDespatch(id),
    enabled: Boolean(id),
  });

  const document = documentQuery.data;

  const previewQuery = useQuery({
    queryKey: greKeys.preview(id),
    queryFn: () => getGrePreview(id),
    enabled: Boolean(id) && previewOpen,
  });

  async function handleDownloadPdf() {
    if (!previewQuery.data) return;
    setPdfPending(true);
    setPdfError(null);
    try {
      await downloadGreGuidePdf(previewQuery.data);
    } catch (error) {
      setPdfError(
        error instanceof Error ? error.message : "No se pudo generar el PDF.",
      );
    } finally {
      setPdfPending(false);
    }
  }

  function storeDocument(next: DespatchRead) {
    queryClient.setQueryData(greKeys.despatch(id), next);
    queryClient.invalidateQueries({ queryKey: ["gre", "despatches"] });
  }

  const emitMutation = useMutation({
    mutationFn: () => emitDespatch(id),
    onSuccess: (next) => {
      setActionError(null);
      storeDocument(next);
    },
    onError: (error) => {
      setEmissionAttempted(true);
      setActionError(
        `${error instanceof Error ? error.message : "No se pudo emitir."} No se reenviará automáticamente; usa Conciliar.`,
      );
      documentQuery.refetch();
    },
  });

  const resendMutation = useMutation({
    mutationFn: () => resendDespatch(id),
    onSuccess: (next) => {
      setActionError(null);
      storeDocument(next);
    },
    onError: (error) => {
      setActionError(
        error instanceof Error ? error.message : "No se pudo reenviar la guía.",
      );
      documentQuery.refetch();
    },
  });

  const reconcileMutation = useMutation({
    mutationFn: () => reconcileDespatch(id),
    onSuccess: (next) => {
      setActionError(null);
      storeDocument(next);
    },
    onError: (error) => {
      setActionError(error instanceof Error ? error.message : "No se pudo conciliar.");
    },
  });

  const artifactMutation = useMutation({
    mutationFn: (kind: GreArtifactKind) => downloadGreArtifact(id, kind),
    onSuccess: (artifact) => {
      setActionError(null);
      saveArtifact(artifact);
    },
    onError: (error) => {
      setActionError(error instanceof Error ? error.message : "No se pudo descargar el artefacto.");
    },
  });

  if (documentQuery.isLoading) {
    return (
      <div className={containerClassName}>
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (documentQuery.error || !document) {
    return (
      <div className={containerClassName}>
        {!embedded ? (
          <Link to="/app/gre" className="text-sm text-primary underline-offset-2 hover:underline">
            ← Volver a la bandeja
          </Link>
        ) : null}
        <Alert title="No se pudo cargar la guía">
          {documentQuery.error instanceof Error
            ? documentQuery.error.message
            : "La guía no existe o no pertenece al tenant actual."}
        </Alert>
      </div>
    );
  }

  const timeline = buildTimeline(document).map((entry) => ({
    timestamp: entry.timestamp,
    event_type: "state_change",
    description: `${entry.title}: ${entry.description}`,
    actor: null,
    metadata: {},
  }));

  const artifacts = availableArtifacts(document);
  const production = isProductionEnvironment(document.environment);
  const uncertain =
    ["TIMEOUT", "RECONCILING"].includes(document.transport_status) ||
    document.tax_status === "UNKNOWN";
  const guideHtml = previewQuery.data ? buildGreGuideHtml(previewQuery.data) : "";

  return (
    <div className={containerClassName}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          {!embedded ? (
            <Link to="/app/gre" className="text-sm text-primary underline-offset-2 hover:underline">
              ← Volver a la bandeja
            </Link>
          ) : null}
          <h1 className={`${embedded ? "" : "mt-1 "}text-2xl font-semibold text-foreground`}>
            {documentLabel(document)}
          </h1>
          <p className="text-sm text-muted-foreground">
            Tipo {document.document_type} · RUC emisor {document.issuer_ruc}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" onClick={() => setPreviewOpen(true)}>
            Ver guía
          </Button>
          <Button type="button" variant="secondary" onClick={() => documentQuery.refetch()} disabled={documentQuery.isFetching}>
            {documentQuery.isFetching ? "Actualizando..." : "Actualizar"}
          </Button>
          {canManage && canEmitDocument(document) && !emissionAttempted ? (
            <Button type="button" onClick={() => emitMutation.mutate()} disabled={emitMutation.isPending || production}>
              {emitMutation.isPending ? "Emitiendo..." : "Emitir GRE"}
            </Button>
          ) : null}
          {canManage && canResendDocument(document) ? (
            <Button
              type="button"
              variant="secondary"
              onClick={() => resendMutation.mutate()}
              disabled={resendMutation.isPending}
            >
              {resendMutation.isPending ? "Reenviando..." : "Reenviar"}
            </Button>
          ) : null}
          {canManage && canReconcileDocument(document) ? (
            <Button
              type="button"
              variant="secondary"
              onClick={() => reconcileMutation.mutate()}
              disabled={reconcileMutation.isPending}
            >
              {reconcileMutation.isPending ? "Conciliando..." : "Conciliar"}
            </Button>
          ) : null}
        </div>
      </div>

      {actionError ? <Alert title="Operación no completada">{actionError}</Alert> : null}

      {production && canEmitDocument(document) ? (
        <Alert title="Emisión deshabilitada en producción">
          Este corte no emite contra producción SUNAT. El documento permanece como
          borrador y no se usa un ambiente de respaldo.
        </Alert>
      ) : null}

      {uncertain ? (
        <Alert title="Estado de transporte incierto">
          No se reenviará la guía. Conciliar consulta el ticket existente y nunca
          dispara un nuevo envío.
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Estado del documento</CardTitle>
          <CardDescription>
            Los estados documental, de transporte y tributario se muestran
            separados.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <DespatchStatuses document={document} />
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Ambiente</dt>
              <dd className="text-foreground">{environmentLabel(document.environment)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Ticket</dt>
              <dd className="break-all font-mono text-xs text-foreground">{document.ticket ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">CDR</dt>
              <dd className="text-foreground">{document.cdr_code ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Observaciones SUNAT</dt>
              <dd className="text-foreground">{document.cdr_description ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Intentos</dt>
              <dd className="text-foreground">{document.attempt_count}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Creado</dt>
              <dd className="text-foreground">{formatDate(document.created_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Actualizado</dt>
              <dd className="text-foreground">{formatDate(document.updated_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">Transporte</dt>
              <dd className="text-foreground">{transportStatusLabel(document.transport_status)}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Hashes y artefactos</CardTitle>
            <CardDescription>
              Descarga decodificando `content_base64` en el navegador. No se
              solicitan credenciales ni certificados.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3">
              <HashRow label="Hash XML" value={document.xml_hash} />
              <HashRow label="Hash ZIP" value={document.zip_hash} />
              <HashRow label="Hash CDR" value={document.cdr_hash} />
            </div>
            {artifacts.length === 0 ? (
              <EmptyState
                title="Sin artefactos disponibles"
                description="El XML, ZIP y CDR aparecen cuando el backend los registra."
              />
            ) : (
              <div className="flex flex-wrap gap-2">
                {artifacts.map((kind) => (
                  <Button
                    key={kind}
                    type="button"
                    variant="secondary"
                    onClick={() => artifactMutation.mutate(kind)}
                    disabled={artifactMutation.isPending && artifactMutation.variables === kind}
                  >
                    {artifactMutation.isPending && artifactMutation.variables === kind
                      ? "Descargando..."
                      : `Descargar ${artifactLabel(kind)}`}
                  </Button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Línea temporal</CardTitle>
            <CardDescription>Borrador, intentos, ticket y CDR.</CardDescription>
          </CardHeader>
          <CardContent>
            <TraceabilityTimeline events={timeline} emptyMessage="Sin eventos registrados" />
          </CardContent>
        </Card>
      </div>

      <Dialog
        open={previewOpen}
        title="Guía de remisión"
        description="Vista de lectura de la guía. No modifica el documento ni dispara emisión."
        onClose={() => {
          setPreviewOpen(false);
          setPdfError(null);
        }}
        maxWidthClassName="max-w-[900px]"
        maxHeightClassName="max-h-[92vh]"
        actions={
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              onClick={handleDownloadPdf}
              disabled={!previewQuery.data || pdfPending}
            >
              {pdfPending ? "Generando PDF..." : "Descargar PDF"}
            </Button>
          </div>
        }
      >
        {pdfError ? <Alert title="No se pudo generar el PDF">{pdfError}</Alert> : null}
        {previewQuery.isLoading ? <Skeleton className="h-[60vh] w-full" /> : null}
        {previewQuery.error ? (
          <Alert title="No se pudo cargar la vista de la guía">
            {previewQuery.error instanceof Error
              ? previewQuery.error.message
              : "La guía no existe o no pertenece al tenant actual."}
          </Alert>
        ) : null}
        {previewQuery.data ? (
          <iframe
            title="Vista de la guía"
            sandbox=""
            srcDoc={guideHtml}
            className="h-[65vh] w-full rounded-md border border-border bg-white"
          />
        ) : null}
      </Dialog>
    </div>
  );
}
