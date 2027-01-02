import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { downloadEmissionZip, getEmissionPreview, getFiscalAnnulmentByOriginal, getFiscalAnnulmentPreview, purgeBetaEmission, retryEmission } from "../api";
import { CreditNoteSection } from "./CreditNoteSection";
import { DebitNoteSection } from "./DebitNoteSection";
import { FiscalAnnulmentSection } from "./FiscalAnnulmentSection";
import { FiscalDocumentPreviewDialog } from "./FiscalDocumentPreviewDialog";
import { FiscalStatusBadge, resolveEmissionStatus } from "./FiscalStatusBadge";
import { FISCAL_PUBLIC_LINK_SECURITY_ATTRS, FISCAL_PUBLIC_LINK_UNAVAILABLE, publicArtifactLinks } from "../fiscalPublicLinks";
import type { FiscalEmission } from "../api";

export type EmissionDetailDialogProps = {
  emission: FiscalEmission | null;
  onClose: () => void;
};

export function EmissionDetailDialog({ emission, onClose }: EmissionDetailDialogProps) {
  const queryClient = useQueryClient();
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [purgeError, setPurgeError] = useState<string | null>(null);
  const [resendError, setResendError] = useState<string | null>(null);
  const [isPurgeConfirmOpen, setIsPurgeConfirmOpen] = useState(false);
  const resendMutation = useMutation({
    mutationFn: (emissionId: string) => retryEmission(emissionId),
    onSuccess: async () => {
      setResendError(null);
      await queryClient.invalidateQueries({ queryKey: ["ventas"] });
    },
    onError: (cause: Error) => setResendError(cause.message),
  });
  const purgeMutation = useMutation({
    mutationFn: (emissionId: string) => purgeBetaEmission(emissionId),
    onSuccess: async () => {
      setPurgeError(null);
      setIsPurgeConfirmOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["ventas"] });
      onClose();
    },
    onError: (cause: Error) => setPurgeError(cause.message),
  });
  const [isCreditNoteOpen, setIsCreditNoteOpen] = useState(false);
  const [isDebitNoteOpen, setIsDebitNoteOpen] = useState(false);
  const [isAnnulmentOpen, setIsAnnulmentOpen] = useState(false);
  const [isAnnulmentPreviewOpen, setIsAnnulmentPreviewOpen] = useState(false);
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const annulmentQuery = useQuery({
    queryKey: ["fiscal-annulment", "original", emission?.id],
    queryFn: () => getFiscalAnnulmentByOriginal(emission!.id),
    enabled: Boolean(emission),
  });
  const fiscalAnnulment = annulmentQuery.data ?? null;
  const previewQuery = useQuery({
    queryKey: ["fiscal-preview", "emission", emission?.id],
    queryFn: () => getEmissionPreview(emission!.id),
    enabled: Boolean(emission),
  });
  const annulmentPreviewQuery = useQuery({
    queryKey: ["fiscal-preview", "annulment", fiscalAnnulment?.id],
    queryFn: () => getFiscalAnnulmentPreview(fiscalAnnulment!.id),
    enabled: Boolean(fiscalAnnulment) && isAnnulmentPreviewOpen,
  });

  useEffect(() => {
    setIsCreditNoteOpen(false);
    setIsDebitNoteOpen(false);
    setIsAnnulmentOpen(false);
    setIsAnnulmentPreviewOpen(false);
    setIsPreviewOpen(false);
    setIsPurgeConfirmOpen(false);
    setPurgeError(null);
    setResendError(null);
  }, [emission]);

  const handleDownloadZip = async () => {
    if (!emission) return;
    setDownloadingZip(true);
    try {
      const download = await downloadEmissionZip(emission.id);
      const bytes = Uint8Array.from(atob(download.content_base64), (character) => character.charCodeAt(0));
      const url = URL.createObjectURL(new Blob([bytes], { type: download.mime_type }));
      const link = document.createElement("a");
      link.href = url;
      link.download = download.filename;
      link.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloadingZip(false);
    }
  };

  const handlePurge = () => {
    if (!emission) return;
    setPurgeError(null);
    setIsPurgeConfirmOpen(true);
  };

  const effectiveStatus = emission ? resolveEmissionStatus(emission) : null;
  const isAcceptedEffective = effectiveStatus === "ACCEPTED" || (effectiveStatus as string) === "ACCEPTED_WITH_OBSERVATIONS";
  const emissionErrorText = emission?.sunat_error_message || emission?.cdr_description || null;

  return (
    <>
      <Dialog
        open={emission !== null}
        title="Detalle de emisión"
        description={emission ? `${emission.document_type} ${emission.document_series}-${emission.document_number}` : undefined}
        onClose={onClose}
        widthClassName="fiscal-dialog-1100"
        maxWidthClassName="fiscal-dialog-1100"
        actions={emission ? (
          <div className="flex flex-wrap justify-end gap-2">
            {!fiscalAnnulment && (emission.document_type === "FACTURA" || emission.document_type === "BOLETA") &&
            isAcceptedEffective ? (
              <Button type="button" variant="secondary" onClick={() => setIsCreditNoteOpen(true)}>
                Nota de crédito
              </Button>
            ) : null}
            {(emission.document_type === "FACTURA" || emission.document_type === "BOLETA") && isAcceptedEffective ? (
              <Button type="button" variant="secondary" onClick={() => setIsDebitNoteOpen(true)}>
                Nota de débito
              </Button>
            ) : null}
            {(emission.document_type === "FACTURA" || emission.document_type === "BOLETA") &&
            isAcceptedEffective ? (
              <Button type="button" variant="secondary" onClick={() => setIsAnnulmentOpen(true)}>
                Anulación fiscal SUNAT
              </Button>
            ) : null}
            {effectiveStatus === "REJECTED" || effectiveStatus === "ERROR" ? (
              <Button
                type="button"
                disabled={resendMutation.isPending}
                onClick={() => resendMutation.mutate(emission.id)}
              >
                {resendMutation.isPending ? "Reenviando…" : "Reenviar a SUNAT"}
              </Button>
            ) : null}
            {emission.cdr_zip_path ? (
              <Button type="button" disabled={downloadingZip} onClick={() => { void handleDownloadZip(); }}>
                {downloadingZip ? "Descargando…" : "Descargar ZIP"}
              </Button>
            ) : null}
            <Button type="button" variant="secondary" onClick={() => setIsPreviewOpen(true)}>
              {emission.document_type === "BOLETA" ? "Mostrar boleta" : "Mostrar factura"}
            </Button>
            {emission.environment === "BETA" ? (
              <Button
                type="button"
                variant="secondary"
                disabled={purgeMutation.isPending}
                onClick={handlePurge}
              >
                {purgeMutation.isPending ? "Eliminando…" : "Eliminar BETA"}
              </Button>
            ) : null}
          </div>
        ) : undefined}
      >
        {emission && (
          <div className="space-y-3 text-sm">
            <div className="flex items-center gap-2">
              <span className="font-medium">Estado:</span>
              <FiscalStatusBadge status={effectiveStatus ?? emission.status} />
            </div>
            {emission.environment ? (
              <div><span className="font-medium">Ambiente:</span> {emission.environment}</div>
            ) : null}
            {purgeError ? (
              <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-destructive">
                {purgeError}
              </div>
            ) : null}
            {resendError ? (
              <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-destructive">
                {resendError}
              </div>
            ) : null}
            {fiscalAnnulment ? (
              <div
                className={
                  fiscalAnnulment.tax_status === "ACCEPTED" || fiscalAnnulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS"
                    ? "rounded-lg border border-destructive/30 bg-destructive/10 p-3"
                    : fiscalAnnulment.tax_status === "UNKNOWN" || fiscalAnnulment.tax_status === "REJECTED"
                      ? "rounded-lg border border-destructive/30 bg-destructive/10 p-3"
                      : "rounded-lg border border-primary/30 bg-primary/10 p-3"
                }
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className={
                    fiscalAnnulment.tax_status === "ACCEPTED" || fiscalAnnulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS"
                      ? "font-medium text-destructive"
                      : fiscalAnnulment.tax_status === "UNKNOWN" || fiscalAnnulment.tax_status === "REJECTED"
                        ? "font-medium text-destructive"
                        : "font-medium text-primary"
                  }>
                    {fiscalAnnulment.tax_status === "ACCEPTED" || fiscalAnnulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS"
                      ? "Comprobante anulado fiscalmente"
                      : fiscalAnnulment.tax_status === "REJECTED"
                        ? "SUNAT rechazó la anulación"
                        : fiscalAnnulment.tax_status === "UNKNOWN"
                        ? "Resultado de anulación incierto"
                        : "Anulación fiscal en proceso"}
                  </div>
                  <span className={
                    fiscalAnnulment.tax_status === "ACCEPTED" || fiscalAnnulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS"
                      ? "rounded-full border border-destructive/30 bg-surface px-2.5 py-1 text-xs font-semibold text-destructive"
                      : fiscalAnnulment.tax_status === "UNKNOWN" || fiscalAnnulment.tax_status === "REJECTED"
                        ? "rounded-full border border-destructive/30 bg-surface px-2.5 py-1 text-xs font-semibold text-destructive"
                        : "rounded-full border border-primary/30 bg-surface px-2.5 py-1 text-xs font-semibold text-primary"
                  }>
                    {fiscalAnnulment.tax_status === "ACCEPTED" || fiscalAnnulment.tax_status === "ACCEPTED_WITH_OBSERVATIONS"
                      ? "ANULADO"
                      : fiscalAnnulment.tax_status === "REJECTED"
                        ? "ANULACIÓN RECHAZADA"
                        : fiscalAnnulment.tax_status === "UNKNOWN"
                        ? "REVISIÓN MANUAL"
                        : "PENDIENTE DE ANULACIÓN"}
                  </span>
                </div>
                <div className="mt-1 text-xs text-muted-foreground">
                  {fiscalAnnulment.identifier} · Estado SUNAT: {fiscalAnnulment.tax_status}
                </div>
                <div className="mt-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => setIsAnnulmentPreviewOpen(true)}
                  >
                    Ver constancia
                  </Button>
                </div>
              </div>
            ) : null}
            {emission.cdr_response_code && (
              <div><span className="font-medium">Código CDR:</span> {emission.cdr_response_code}</div>
            )}
            {emission.cdr_description && (
              <div><span className="font-medium">Descripción CDR:</span> {emission.cdr_description}</div>
            )}
            {emission.sunat_code && (
              <div><span className="font-medium">Código SUNAT:</span> {emission.sunat_code}</div>
            )}
            {emission.sunat_description && (
              <div><span className="font-medium">Descripción SUNAT:</span> {emission.sunat_description}</div>
            )}
            {!isAcceptedEffective && emission.sunat_error_code && (
              <div><span className="font-medium">Error código:</span> {emission.sunat_error_code}</div>
            )}
            {!isAcceptedEffective && emissionErrorText && (
              <div><span className="font-medium">Error mensaje:</span> {emissionErrorText}</div>
            )}
            {emission.xml_signed_hash && (
              <div><span className="font-medium">XML hash:</span> <code className="break-all text-xs">{emission.xml_signed_hash}</code></div>
            )}
            {emission.xml_filename && (
              <div><span className="font-medium">XML filename:</span> {emission.xml_filename}</div>
            )}
            <div><span className="font-medium">Intentos:</span> {emission.attempt_count}</div>
            {emission.last_attempt_at && (
              <div><span className="font-medium">Último intento:</span> {new Date(emission.last_attempt_at).toLocaleString()}</div>
            )}
            <div><span className="font-medium">Creado:</span> {new Date(emission.created_at).toLocaleString()}</div>
            {(emission.document_type === "FACTURA" || emission.document_type === "BOLETA") &&
            ["ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"].includes(String(effectiveStatus)) ? (
              <section className="space-y-1 rounded-lg border border-border/60 p-3" data-testid="public-links-section">
                <h3 className="font-medium">Enlaces públicos</h3>
                <ul className="space-y-1">
                  {publicArtifactLinks(emission.public_links).map((item) => (
                    <li key={item.kind} className="flex items-center gap-2">
                      <span className="font-medium">{item.label}:</span>
                      {item.available && item.href ? (
                        <a
                          href={item.href}
                          {...FISCAL_PUBLIC_LINK_SECURITY_ATTRS}
                          className="text-primary underline underline-offset-2"
                        >
                          Abrir {item.label}
                        </a>
                      ) : (
                        <span aria-disabled="true" className="text-muted-foreground">
                          {FISCAL_PUBLIC_LINK_UNAVAILABLE}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
          </div>
        )}
      </Dialog>

      <Dialog
        open={isPurgeConfirmOpen && emission !== null}
        title="Eliminar comprobante BETA"
        description={
          emission
            ? `${emission.document_type} ${emission.document_series}-${emission.document_number}`
            : undefined
        }
        onClose={() => {
          if (!purgeMutation.isPending) setIsPurgeConfirmOpen(false);
        }}
        maxWidthClassName="max-w-xl"
        zIndexClassName="fiscal-dialog-overlay"
        actions={
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={purgeMutation.isPending}
              onClick={() => setIsPurgeConfirmOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              disabled={purgeMutation.isPending}
              onClick={() => emission && purgeMutation.mutate(emission.id)}
            >
              {purgeMutation.isPending ? "Eliminando…" : "Eliminar definitivamente"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-sm">
          <p>
            Se eliminará <strong>definitivamente</strong> el comprobante BETA{" "}
            <strong>
              {emission ? `${emission.document_series}-${emission.document_number}` : ""}
            </strong>
            , sus ítems, notas de crédito/débito, anulaciones asociadas y el pedido de venta
            completo cuando no tenga otras emisiones.
          </p>
          <p className="text-muted-foreground">
            Esta acción no se puede deshacer y libera el correlativo para poder emitirlo
            nuevamente en otro entorno.
          </p>
          {purgeError ? (
            <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-destructive">
              {purgeError}
            </div>
          ) : null}
        </div>
      </Dialog>

      <Dialog
        open={isAnnulmentOpen && emission !== null}
        title="Anulación fiscal SUNAT"
        description={
          emission
            ? `${emission.document_type} ${emission.document_series}-${emission.document_number}`
            : undefined
        }
        onClose={() => setIsAnnulmentOpen(false)}
        maxWidthClassName="max-w-2xl"
        zIndexClassName="fiscal-dialog-overlay"
      >
        {emission ? <FiscalAnnulmentSection emission={emission} /> : null}
      </Dialog>

      <Dialog
        open={isDebitNoteOpen && emission !== null}
        title="Nota de débito"
        description="Incremento fiscal SUNAT tipo 08"
        onClose={() => setIsDebitNoteOpen(false)}
        widthClassName="fiscal-dialog-1100"
        maxWidthClassName="fiscal-dialog-1100"
        zIndexClassName="fiscal-dialog-overlay"
      >
        {emission ? <DebitNoteSection emission={emission} /> : null}
      </Dialog>

      <Dialog
        open={isCreditNoteOpen && emission !== null}
        title="Nota de crédito"
        description={
          emission
            ? `${emission.document_type} ${emission.document_series}-${emission.document_number}`
            : undefined
        }
        onClose={() => setIsCreditNoteOpen(false)}
        widthClassName="fiscal-dialog-1100"
        maxWidthClassName="fiscal-dialog-1100"
        zIndexClassName="fiscal-dialog-overlay"
      >
        {emission ? <CreditNoteSection emission={emission} /> : null}
      </Dialog>

      <FiscalDocumentPreviewDialog
        open={isPreviewOpen && emission !== null}
        preview={previewQuery.data ?? null}
        loading={previewQuery.isLoading}
        error={
          previewQuery.error instanceof Error
            ? previewQuery.error.message
            : previewQuery.isError
              ? "No se pudo cargar la previsualización fiscal."
              : null
        }
        onClose={() => setIsPreviewOpen(false)}
      />

      <FiscalDocumentPreviewDialog
        open={isAnnulmentPreviewOpen && fiscalAnnulment !== null}
        preview={annulmentPreviewQuery.data ?? null}
        loading={annulmentPreviewQuery.isLoading}
        error={
          annulmentPreviewQuery.error instanceof Error
            ? annulmentPreviewQuery.error.message
            : annulmentPreviewQuery.isError
              ? "No se pudo cargar la constancia de anulación."
              : null
        }
        onClose={() => setIsAnnulmentPreviewOpen(false)}
      />
    </>
  );
}
