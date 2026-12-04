import { useEffect, useState } from "react";
import { useQuery } from "../../../../../apps/web/src/lib/react-query";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { downloadEmissionZip, getFiscalAnnulmentByOriginal } from "../api";
import { CreditNoteSection } from "./CreditNoteSection";
import { DebitNoteSection } from "./DebitNoteSection";
import { FiscalAnnulmentSection } from "./FiscalAnnulmentSection";
import { FiscalStatusBadge } from "./FiscalStatusBadge";
import type { FiscalEmission } from "../api";

export type EmissionDetailDialogProps = {
  emission: FiscalEmission | null;
  onClose: () => void;
};

export function EmissionDetailDialog({ emission, onClose }: EmissionDetailDialogProps) {
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [isCreditNoteOpen, setIsCreditNoteOpen] = useState(false);
  const [isDebitNoteOpen, setIsDebitNoteOpen] = useState(false);
  const [isAnnulmentOpen, setIsAnnulmentOpen] = useState(false);
  const annulmentQuery = useQuery({
    queryKey: ["fiscal-annulment", "original", emission?.id],
    queryFn: () => getFiscalAnnulmentByOriginal(emission!.id),
    enabled: Boolean(emission),
  });
  const fiscalAnnulment = annulmentQuery.data ?? null;

  useEffect(() => {
    setIsCreditNoteOpen(false);
    setIsDebitNoteOpen(false);
    setIsAnnulmentOpen(false);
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

  return (
    <>
      <Dialog
        open={emission !== null}
        title="Detalle de emisión"
        description={emission ? `${emission.document_type} ${emission.document_series}-${emission.document_number}` : undefined}
        onClose={onClose}
        widthClassName="fiscal-dialog-600"
        maxWidthClassName="fiscal-dialog-600"
        actions={emission ? (
          <div className="flex flex-wrap justify-end gap-2">
            {!fiscalAnnulment && (emission.document_type === "FACTURA" || emission.document_type === "BOLETA") &&
            (emission.status === "ACCEPTED" || (emission.status as string) === "ACCEPTED_WITH_OBSERVATIONS") ? (
              <Button type="button" variant="secondary" onClick={() => setIsCreditNoteOpen(true)}>
                Nota de crédito
              </Button>
            ) : null}
            {(emission.document_type === "FACTURA" || emission.document_type === "BOLETA") && (emission.status === "ACCEPTED" || (emission.status as string) === "ACCEPTED_WITH_OBSERVATIONS") ? (
              <Button type="button" variant="secondary" onClick={() => setIsDebitNoteOpen(true)}>
                Nota de débito
              </Button>
            ) : null}
            {(emission.document_type === "FACTURA" || emission.document_type === "BOLETA") &&
            (emission.status === "ACCEPTED" || (emission.status as string) === "ACCEPTED_WITH_OBSERVATIONS") ? (
              <Button type="button" variant="secondary" onClick={() => setIsAnnulmentOpen(true)}>
                Anulación fiscal SUNAT
              </Button>
            ) : null}
            {emission.cdr_zip_path ? (
              <Button type="button" disabled={downloadingZip} onClick={() => { void handleDownloadZip(); }}>
                {downloadingZip ? "Descargando…" : "Descargar ZIP"}
              </Button>
            ) : null}
          </div>
        ) : undefined}
      >
        {emission && (
          <div className="space-y-3 text-sm">
            <div className="flex items-center gap-2">
              <span className="font-medium">Estado:</span>
              <FiscalStatusBadge status={emission.status} />
            </div>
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
              </div>
            ) : null}
            {emission.sunat_code && (
              <div><span className="font-medium">Código SUNAT:</span> {emission.sunat_code}</div>
            )}
            {emission.sunat_description && (
              <div><span className="font-medium">Descripción SUNAT:</span> {emission.sunat_description}</div>
            )}
            {emission.sunat_error_code && (
              <div><span className="font-medium">Error código:</span> {emission.sunat_error_code}</div>
            )}
            {emission.sunat_error_message && (
              <div><span className="font-medium">Error mensaje:</span> {emission.sunat_error_message}</div>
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
          </div>
        )}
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
        maxWidthClassName="max-w-2xl"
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
        maxWidthClassName="max-w-2xl"
        zIndexClassName="fiscal-dialog-overlay"
      >
        {emission ? <CreditNoteSection emission={emission} /> : null}
      </Dialog>
    </>
  );
}
