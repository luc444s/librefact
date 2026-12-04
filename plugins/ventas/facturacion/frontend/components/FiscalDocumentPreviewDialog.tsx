import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";

import {
  downloadFiscalDocumentPdf,
  fiscalPreviewDescription,
  fiscalPreviewTitle,
} from "../fiscalDocumentPreview";
import type { FiscalDocumentPreview as FiscalDocumentPreviewData } from "../api";
import { FiscalDocumentPreview } from "./FiscalDocumentPreview";

export type FiscalDocumentPreviewDialogProps = {
  open: boolean;
  preview: FiscalDocumentPreviewData | null;
  loading?: boolean;
  error?: string | null;
  onClose: () => void;
};

export function FiscalDocumentPreviewDialog({
  open,
  preview,
  loading = false,
  error = null,
  onClose,
}: FiscalDocumentPreviewDialogProps) {
  const title = preview
    ? fiscalPreviewTitle(preview.kind, preview.document.document_type)
    : "Previsualización fiscal";
  const description = preview ? fiscalPreviewDescription(preview.kind) : undefined;

  return (
    <Dialog
      open={open}
      title={title}
      description={description}
      onClose={onClose}
      widthClassName="fiscal-dialog-1100"
      maxWidthClassName="fiscal-dialog-1100"
      zIndexClassName="fiscal-dialog-overlay-top"
      actions={
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
          >
            Cerrar
          </Button>
          <Button
            type="button"
            disabled={!preview}
            onClick={() => {
              if (preview) void downloadFiscalDocumentPdf(preview);
            }}
          >
            Descargar PDF
          </Button>
        </div>
      }
    >
      <FiscalDocumentPreview preview={preview} loading={loading} error={error} />
    </Dialog>
  );
}
