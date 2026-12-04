import { useState } from "react";

import { useQuery, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Input } from "@systutor/shell/ui/input";

import { createFiscalAnnulment, getFiscalAnnulmentPreview, reconcileFiscalAnnulment } from "../api";
import type { FiscalAnnulment, FiscalEmission } from "../api";
import { FiscalDocumentPreviewDialog } from "./FiscalDocumentPreviewDialog";

function idempotencyKey(emissionId: string) {
  return `annulment-${emissionId}-${crypto.randomUUID()}`;
}

export function FiscalAnnulmentSection({ emission }: { emission: FiscalEmission }) {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [annulment, setAnnulment] = useState<FiscalAnnulment | null>(null);
  const [consulting, setConsulting] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const previewQuery = useQuery({
    queryKey: ["fiscal-preview", "annulment", annulment?.id],
    queryFn: () => getFiscalAnnulmentPreview(annulment!.id),
    enabled: Boolean(annulment) && previewOpen,
  });

  const communication = emission.document_type === "BOLETA" ? "RC" : "RA";

  async function submit() {
    const normalizedReason = reason.trim();
    if (!normalizedReason) {
      setError("Ingresa el motivo de la anulación fiscal.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      setAnnulment(
        await createFiscalAnnulment(
          emission.id,
          normalizedReason,
          idempotencyKey(emission.id),
        ),
      );
      await queryClient.invalidateQueries({ queryKey: ["fiscal-annulments"] });
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo solicitar la anulación.");
    } finally {
      setSubmitting(false);
    }
  }

  if (annulment) {
    return (
      <div className="space-y-3 text-sm">
        <Alert title="Solicitud enviada a SUNAT">
          Recibir la solicitud o el ticket no significa que la anulación haya sido aceptada.
        </Alert>
        <dl className="grid gap-3 sm:grid-cols-2">
          <div><dt className="text-xs uppercase text-muted-foreground">Comunicación</dt><dd>{annulment.communication_type}</dd></div>
          <div><dt className="text-xs uppercase text-muted-foreground">Identificador</dt><dd>{annulment.identifier}</dd></div>
          <div><dt className="text-xs uppercase text-muted-foreground">Estado fiscal</dt><dd>{annulment.tax_status}</dd></div>
          <div><dt className="text-xs uppercase text-muted-foreground">Ticket</dt><dd className="break-all">{annulment.ticket ?? "Pendiente"}</dd></div>
        </dl>
        <div className="flex justify-end">
          <Button
            type="button"
            variant="secondary"
            onClick={() => setPreviewOpen(true)}
          >
            Ver constancia
          </Button>
        </div>
        {annulment.ticket && (annulment.tax_status === "PENDING" || annulment.tax_status === "UNKNOWN") ? (
          <div className="flex justify-end">
            <Button
              type="button"
              variant="secondary"
              disabled={consulting}
              onClick={() => {
                setConsulting(true);
                void reconcileFiscalAnnulment(annulment.id)
                  .then(async (updated) => {
                    setAnnulment(updated);
                    await queryClient.invalidateQueries({ queryKey: ["fiscal-annulments"] });
                  })
                  .catch((requestError) => {
                    setError(requestError instanceof Error ? requestError.message : "No se pudo consultar SUNAT.");
                  })
                  .finally(() => setConsulting(false));
              }}
            >
              {consulting ? "Consultando…" : "Consultar resultado SUNAT"}
            </Button>
          </div>
        ) : null}
        <FiscalDocumentPreviewDialog
          open={previewOpen}
          preview={previewQuery.data ?? null}
          loading={previewQuery.isLoading}
          error={
            previewQuery.error instanceof Error
              ? previewQuery.error.message
              : previewQuery.isError
                ? "No se pudo cargar la constancia de anulación."
                : null
          }
          onClose={() => setPreviewOpen(false)}
        />
      </div>
    );
  }

  return (
    <div className="space-y-4 text-sm">
      <Alert title={`Anulación fiscal mediante ${communication}`}>
        Esta operación comunica la anulación tributaria a SUNAT. No crea una nota de crédito
        ni cancela comercialmente la venta.
      </Alert>
      {error ? <Alert title="No se pudo solicitar la anulación">{error}</Alert> : null}
      <label className="block space-y-1.5">
        <span className="font-medium text-foreground">Motivo</span>
        <Input
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          maxLength={500}
          disabled={submitting}
          placeholder="Describe el motivo para SUNAT"
        />
      </label>
      <div className="flex justify-end">
        <Button type="button" disabled={submitting || !reason.trim()} onClick={() => { void submit(); }}>
          {submitting ? "Enviando…" : "Solicitar anulación fiscal"}
        </Button>
      </div>
    </div>
  );
}
