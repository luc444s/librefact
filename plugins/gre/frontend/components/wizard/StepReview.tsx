import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@systutor/shell/ui/card";

import {
  environmentLabel,
  isProductionEnvironment,
  optionLabel,
  TRANSFER_CODE_OPTIONS,
  TRANSFER_MODE_OPTIONS,
} from "../../form/catalogs";
import { canEmitDocument, canReconcileDocument, documentLabel } from "../../form/display";
import type { DespatchFormState, DespatchRead, GreFormIssue, GreStepId } from "../../types";
import { DespatchStatuses } from "../StatusBadges";

function SummaryList({ items }: { items: Array<[string, string]> }) {
  return (
    <dl className="grid gap-2 text-sm sm:grid-cols-2">
      {items.map(([label, value]) => (
        <div key={label} className="space-y-0.5">
          <dt className="text-xs uppercase tracking-wide text-muted-foreground">{label}</dt>
          <dd className="text-foreground">{value || "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

function partySummary(party: DespatchFormState["recipient"]): string {
  if (!party.name && !party.docNumber) return "";
  return `${party.name} · ${party.docType}-${party.docNumber}`;
}

export function StepReview({
  form,
  issues,
  createdDocument,
  creating,
  emitting,
  reconciling,
  emissionAttempted,
  actionError,
  onGoToStep,
  onCreateDraft,
  onEmit,
  onReconcile,
  onNewDespatch,
  onOpenDetail,
}: {
  form: DespatchFormState;
  issues: GreFormIssue[];
  createdDocument: DespatchRead | null;
  creating: boolean;
  emitting: boolean;
  reconciling: boolean;
  emissionAttempted: boolean;
  actionError: string | null;
  onGoToStep: (step: GreStepId) => void;
  onCreateDraft: () => void;
  onEmit: () => void;
  onReconcile: () => void;
  onNewDespatch: () => void;
  onOpenDetail: () => void;
}) {
  if (createdDocument) {
    const production = isProductionEnvironment(createdDocument.environment);
    const timeout = ["TIMEOUT", "RECONCILING", "TRANSPORT_ERROR"].includes(
      createdDocument.transport_status,
    ) || createdDocument.tax_status === "UNKNOWN";
    return (
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle>Borrador creado</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              El backend asignó el correlativo. La emisión es una acción separada y
              explícita.
            </p>
            <div className="flex flex-wrap items-center gap-4">
              <span className="text-lg font-semibold text-foreground">
                {documentLabel(createdDocument)}
              </span>
              <DespatchStatuses document={createdDocument} />
            </div>
            <SummaryList
              items={[
                ["Ambiente", environmentLabel(createdDocument.environment)],
                ["Tipo", createdDocument.document_type],
                ["Ticket", createdDocument.ticket ?? "—"],
                ["CDR", createdDocument.cdr_code ?? "—"],
              ]}
            />
            {production ? (
              <Alert title="Emisión deshabilitada en producción">
                El documento quedó como borrador. Este corte no emite contra
                producción SUNAT ni usa datos ficticios.
              </Alert>
            ) : null}
            {timeout ? (
              <Alert title="Estado incierto o timeout">
                No se reenviará la guía. Usa Conciliar para consultar el ticket
                existente.
              </Alert>
            ) : null}
            {actionError ? (
              <Alert title="No se pudo completar la operación">{actionError}</Alert>
            ) : null}
            <div className="flex flex-wrap gap-2">
              {canEmitDocument(createdDocument) && !emissionAttempted ? (
                <Button type="button" onClick={onEmit} disabled={emitting}>
                  {emitting ? "Emitiendo..." : "Emitir GRE"}
                </Button>
              ) : null}
              {canReconcileDocument(createdDocument) ? (
                <Button type="button" variant="secondary" onClick={onReconcile} disabled={reconciling}>
                  {reconciling ? "Conciliando..." : "Conciliar"}
                </Button>
              ) : null}
              <Button type="button" variant="secondary" onClick={onOpenDetail}>
                Ver detalle y artefactos
              </Button>
              <Button type="button" variant="secondary" onClick={onNewDespatch}>
                Nueva guía
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  const errorsByStep = new Map<GreStepId, GreFormIssue[]>();
  for (const issue of issues) {
    errorsByStep.set(issue.step, [...(errorsByStep.get(issue.step) ?? []), issue]);
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Tipo y serie</CardTitle></CardHeader>
          <CardContent>
            <SummaryList
              items={[
                ["Tipo", form.documentType === "31" ? "31 — Transportista" : "09 — Remitente"],
                ["Ambiente", environmentLabel(form.environment)],
                ["Serie", form.series || "—"],
                ["Correlativo", "se asignará al emitir"],
                ["Emisión", form.issueDate],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Partes</CardTitle></CardHeader>
          <CardContent>
            <SummaryList
              items={[
                ["Emisor", form.issuerName],
                ["Destinatario", partySummary(form.recipient)],
                ["Remitente", partySummary(form.sender)],
                ["Transportista MTC", form.carrier.mtc],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Traslado</CardTitle></CardHeader>
          <CardContent>
            <SummaryList
              items={[
                ["Motivo", optionLabel(TRANSFER_CODE_OPTIONS, form.shipment.transferCode)],
                ["Modalidad", optionLabel(TRANSFER_MODE_OPTIONS, form.shipment.transferMode)],
                ["Inicio", form.shipment.transferDate],
                ["Peso", `${form.shipment.weightTotal || "—"} ${form.shipment.weightUnit}`],
                ["Partida", `${form.shipment.departure.ubigeo} ${form.shipment.departure.address}`],
                ["Llegada", `${form.shipment.arrival.ubigeo} ${form.shipment.arrival.address}`],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Vehículos y conductores</CardTitle></CardHeader>
          <CardContent>
            <SummaryList
              items={[
                ["Vehículo principal", form.vehicle.plate],
                ["Vehículos secundarios", String(form.secondaryVehicles.length)],
                ["Conductor principal", `${form.driver.firstName} ${form.driver.familyName}`.trim()],
                ["Conductores secundarios", String(form.secondaryDrivers.length)],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Bienes</CardTitle></CardHeader>
          <CardContent>
            <ul className="space-y-1 text-sm">
              {form.items.map((item, index) => (
                <li key={`summary-item-${index}`} className="text-foreground">
                  {item.quantity} {item.unit} · {item.code} — {item.description}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Condicionales</CardTitle></CardHeader>
          <CardContent>
            <SummaryList
              items={[
                ["Documentos relacionados", String(form.relatedDocuments.length)],
                ["Subcontratador", partySummary(form.subcontractor)],
                ["Pagador", partySummary(form.payer)],
                ["Indicadores", String(form.shipment.indicators.length)],
              ]}
            />
          </CardContent>
        </Card>
      </div>

      {issues.length > 0 ? (
        <Alert title={`Preflight con ${issues.length} ${issues.length === 1 ? "error" : "errores"}`}>
          <ul className="space-y-1">
            {Array.from(errorsByStep.entries()).map(([step, stepIssues]) => (
              <li key={step}>
                <button
                  type="button"
                  className="text-left underline underline-offset-2"
                  onClick={() => onGoToStep(step)}
                >
                  Paso {step}: {stepIssues.length} {stepIssues.length === 1 ? "error" : "errores"}
                </button>
                <ul className="ml-4 list-disc">
                  {stepIssues.map((issue) => (
                    <li key={`${issue.field}-${issue.message}`}>{issue.message}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {actionError ? (
        <Alert title="No se pudo crear el borrador">{actionError}</Alert>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button type="button" onClick={onCreateDraft} disabled={issues.length > 0 || creating}>
          {creating ? "Creando borrador..." : "Crear borrador"}
        </Button>
        <span className="self-center text-xs text-muted-foreground">
          El borrador se crea con emit=false. La emisión se habilita después.
        </span>
      </div>
    </div>
  );
}
