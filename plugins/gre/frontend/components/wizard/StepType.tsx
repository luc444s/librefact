import { Alert } from "@systutor/shell/ui/alert";

import {
  GRE_DOCUMENT_TYPE_OPTIONS,
  optionLabel,
} from "../../form/catalogs";
import { SelectField, TextField } from "../FormField";
import type { DespatchFormState, GreFormIssue, SeriesRead } from "../../types";
import { errorFor, seriesSelectOptions } from "./shared";

type StepTypeProps = {
  form: DespatchFormState;
  onChange: (next: DespatchFormState) => void;
  issues: GreFormIssue[];
  series: SeriesRead[];
  seriesLoading?: boolean;
  seriesError?: string | null;
};

export function StepType({
  form,
  onChange,
  issues,
  series,
  seriesLoading,
  seriesError,
}: StepTypeProps) {
  const options = seriesSelectOptions(series, form.documentType);
  const selectedSeriesHint = form.series
    ? `Serie ${form.series} para ${optionLabel(GRE_DOCUMENT_TYPE_OPTIONS, form.documentType)}.`
    : "Selecciona una serie habilitada para el tipo y ambiente.";

  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <SelectField
          id="gre-document-type"
          label="Tipo de guía"
          required
          value={form.documentType}
          onChange={(value) => {
            const documentType = value === "31" ? "31" : "09";
            const nextOptions = seriesSelectOptions(series, documentType);
            onChange({
              ...form,
              documentType,
              series: nextOptions[0]?.value ?? "",
              shipment: {
                ...form.shipment,
                indicators: documentType === "31" ? form.shipment.indicators : [],
              },
            });
          }}
          options={GRE_DOCUMENT_TYPE_OPTIONS}
        />
        {!seriesLoading && options.length === 0 ? (
          <TextField
            id="gre-series"
            label="Serie"
            required
            maxLength={4}
            value={form.series}
            onChange={(event) => onChange({ ...form, series: event.target.value.toUpperCase() })}
            hint={`Sin series configuradas. Escribe una serie ${form.documentType === "31" ? "V###" : "T###"} existente.`}
            error={errorFor(issues, "series")}
          />
        ) : (
          <SelectField
            id="gre-series"
            label="Serie"
            required
            value={form.series}
            onChange={(value) => onChange({ ...form, series: value })}
            options={options}
            placeholder={seriesLoading ? "Cargando series..." : "Selecciona una serie"}
            hint={selectedSeriesHint}
            error={errorFor(issues, "series")}
            disabled={seriesLoading || options.length === 0}
          />
        )}
        <TextField
          id="gre-issue-date"
          label="Fecha de emisión"
          type="date"
          required
          value={form.issueDate}
          onChange={(event) => onChange({ ...form, issueDate: event.target.value })}
          error={errorFor(issues, "issueDate")}
        />
      </div>

      {seriesError ? (
        <Alert title="No se pudieron cargar las series">{seriesError}</Alert>
      ) : options.length === 0 && !seriesLoading ? (
        <Alert title="No hay series compatibles">
          Crea una serie {form.documentType === "31" ? "V###" : "T###"} para este
          ambiente en Configuración → Series y correlativos antes de continuar.
        </Alert>
      ) : null}
    </div>
  );
}
