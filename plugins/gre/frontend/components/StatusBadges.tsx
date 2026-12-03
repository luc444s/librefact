import { Badge } from "@systutor/shell/ui/badge";

import {
  documentStatusLabel,
  taxStatusLabel,
  transportStatusLabel,
} from "../form/display";
import type { DespatchRead } from "../types";

const DOCUMENT_CLASSES: Record<string, string> = {
  DRAFT: "border-border bg-muted text-muted-foreground",
  ISSUED: "border-primary/30 bg-primary/10 text-primary",
};

const TRANSPORT_CLASSES: Record<string, string> = {
  PENDING: "border-border bg-muted text-muted-foreground",
  SENDING: "border-primary/30 bg-primary/10 text-primary",
  SENT: "border-primary/30 bg-primary/10 text-primary",
  TIMEOUT: "border-destructive/30 bg-destructive/10 text-destructive",
  RECONCILING: "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-700/50 dark:bg-amber-500/10 dark:text-amber-100",
  DELIVERED: "border-success/30 bg-success/10 text-success",
  TRANSPORT_ERROR: "border-destructive/30 bg-destructive/10 text-destructive",
};

const TAX_CLASSES: Record<string, string> = {
  PENDING: "border-border bg-muted text-muted-foreground",
  ACCEPTED: "border-success/30 bg-success/10 text-success",
  ACCEPTED_WITH_OBSERVATIONS: "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-700/50 dark:bg-amber-500/10 dark:text-amber-100",
  REJECTED: "border-destructive/30 bg-destructive/10 text-destructive",
  UNKNOWN: "border-border bg-secondary text-secondary-foreground",
};

export function DocumentStatusBadge({ status }: { status: string }) {
  return (
    <span className="inline-flex flex-col gap-0.5">
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Documental</span>
      <Badge className={DOCUMENT_CLASSES[status] ?? "border-border bg-muted text-muted-foreground"}>
        {documentStatusLabel(status)}
      </Badge>
    </span>
  );
}

export function TransportStatusBadge({ status }: { status: string }) {
  return (
    <span className="inline-flex flex-col gap-0.5">
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Transporte</span>
      <Badge className={TRANSPORT_CLASSES[status] ?? "border-border bg-muted text-muted-foreground"}>
        {transportStatusLabel(status)}
      </Badge>
    </span>
  );
}

export function TaxStatusBadge({ status }: { status: string }) {
  return (
    <span className="inline-flex flex-col gap-0.5">
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Tributario</span>
      <Badge className={TAX_CLASSES[status] ?? "border-border bg-muted text-muted-foreground"}>
        {taxStatusLabel(status)}
      </Badge>
    </span>
  );
}

export function DespatchStatuses({ document }: { document: DespatchRead }) {
  return (
    <div className="flex flex-wrap gap-4">
      <DocumentStatusBadge status={document.doc_status} />
      <TransportStatusBadge status={document.transport_status} />
      <TaxStatusBadge status={document.tax_status} />
    </div>
  );
}
