import { Badge } from "@systutor/shell/ui/badge";
import type { FiscalEmissionStatus } from "../api";

const STATUS_CONFIG: Record<FiscalEmissionStatus, { label: string; className: string }> = {
  PENDING: { label: "Pendiente", className: "border-border bg-muted text-muted-foreground" },
  SENDING: { label: "Enviando", className: "border-primary/30 bg-primary/10 text-primary" },
  ACCEPTED: { label: "Aceptado", className: "border-success/30 bg-success/10 text-success" },
  REJECTED: { label: "Rechazado", className: "border-destructive/30 bg-destructive/10 text-destructive" },
  ERROR: { label: "Error", className: "border-warning/30 bg-warning/10 text-warning" },
  UNKNOWN: { label: "Desconocido", className: "border-border bg-secondary text-secondary-foreground" },
};

export function FiscalStatusBadge({ status }: { status: FiscalEmissionStatus }) {
  const config = STATUS_CONFIG[status] ?? STATUS_CONFIG.UNKNOWN;
  return <Badge className={config.className}>{config.label}</Badge>;
}
