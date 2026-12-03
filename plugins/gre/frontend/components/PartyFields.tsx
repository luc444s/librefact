import { DOCUMENT_TYPE_OPTIONS } from "../form/catalogs";
import type { GreFormIssue, PartyInput } from "../types";
import { SelectField, TextField } from "./FormField";
import { errorFor } from "./wizard/shared";

export function PartyFields({
  idPrefix,
  legend,
  party,
  onChange,
  issues,
  required,
  hint,
}: {
  idPrefix: string;
  legend: string;
  party: PartyInput;
  onChange: (party: PartyInput) => void;
  issues: GreFormIssue[];
  required?: boolean;
  hint?: string;
}) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-border p-4">
      <legend className="px-1 text-sm font-semibold text-foreground">{legend}</legend>
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
      <div className="grid gap-3 md:grid-cols-[160px_1fr_1fr]">
        <SelectField
          id={`${idPrefix}-doc-type`}
          label="Tipo de documento"
          required={required}
          value={party.docType}
          onChange={(value) => onChange({ ...party, docType: value })}
          options={DOCUMENT_TYPE_OPTIONS}
          error={errorFor(issues, `${idPrefix}.docType`)}
        />
        <TextField
          id={`${idPrefix}-doc-number`}
          label="Número de documento"
          required={required}
          value={party.docNumber}
          onChange={(event) => onChange({ ...party, docNumber: event.target.value })}
          error={errorFor(issues, `${idPrefix}.docNumber`)}
          autoComplete="off"
        />
        <TextField
          id={`${idPrefix}-name`}
          label="Nombre o razón social"
          required={required}
          value={party.name}
          onChange={(event) => onChange({ ...party, name: event.target.value })}
          error={errorFor(issues, `${idPrefix}.name`)}
          autoComplete="off"
        />
      </div>
    </fieldset>
  );
}
