import { useMemo } from "react";

import { buildFiscalDocumentHtml, fiscalPreviewTitle } from "../fiscalDocumentPreview";
import type { FiscalDocumentPreview as FiscalDocumentPreviewData } from "../api";

export type FiscalDocumentPreviewProps = {
  preview: FiscalDocumentPreviewData | null;
  loading?: boolean;
  error?: string | null;
};

export function FiscalDocumentPreview({
  preview,
  loading = false,
  error = null,
}: FiscalDocumentPreviewProps) {
  const html = useMemo(
    () => (preview ? buildFiscalDocumentHtml(preview) : ""),
    [preview],
  );

  if (loading) {
    return (
      <div className="flex min-h-[420px] items-center justify-center rounded-md border border-border bg-white text-sm text-black">
        Generando previsualización…
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">
        {error}
      </div>
    );
  }

  if (!preview) {
    return (
      <div className="flex min-h-[420px] items-center justify-center rounded-md border border-border bg-white text-sm text-black">
        Sin previsualización disponible.
      </div>
    );
  }

  return (
    <iframe
      srcDoc={html}
      sandbox=""
      title={fiscalPreviewTitle(preview.kind, preview.document.document_type)}
      className="h-[70vh] min-h-[420px] w-full rounded-md border border-border bg-white"
    />
  );
}
