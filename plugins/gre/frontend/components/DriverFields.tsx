import { DOCUMENT_TYPE_OPTIONS } from "../form/catalogs";
import type { DriverInput, GreFormIssue } from "../types";
import { SelectField, TextField } from "./FormField";
import { errorFor } from "./wizard/shared";

export function DriverFields({
  idPrefix,
  driver,
  onChange,
  issues,
  label,
}: {
  idPrefix: string;
  driver: DriverInput;
  onChange: (driver: DriverInput) => void;
  issues: GreFormIssue[];
  label: string;
}) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-border p-4">
      <legend className="px-1 text-sm font-semibold text-foreground">{label}</legend>
      <div className="grid gap-3 md:grid-cols-2">
        <SelectField
          id={`${idPrefix}-doc-type`}
          label="Tipo de documento"
          required
          value={driver.docType}
          onChange={(value) => onChange({ ...driver, docType: value })}
          options={DOCUMENT_TYPE_OPTIONS}
          error={errorFor(issues, `${idPrefix}.docType`)}
        />
        <TextField
          id={`${idPrefix}-doc-number`}
          label="Número de documento"
          required
          value={driver.docNumber}
          onChange={(event) => onChange({ ...driver, docNumber: event.target.value })}
          error={errorFor(issues, `${idPrefix}.docNumber`)}
        />
        <TextField
          id={`${idPrefix}-first-name`}
          label="Nombres"
          required
          value={driver.firstName}
          onChange={(event) => onChange({ ...driver, firstName: event.target.value })}
          error={errorFor(issues, `${idPrefix}.firstName`)}
        />
        <TextField
          id={`${idPrefix}-family-name`}
          label="Apellidos"
          required
          value={driver.familyName}
          onChange={(event) => onChange({ ...driver, familyName: event.target.value })}
          error={errorFor(issues, `${idPrefix}.familyName`)}
        />
        <TextField
          id={`${idPrefix}-license`}
          label="Licencia de conducir"
          required
          value={driver.license}
          onChange={(event) => onChange({ ...driver, license: event.target.value.toUpperCase() })}
          error={errorFor(issues, `${idPrefix}.license`)}
          hint="9 o 10 caracteres."
        />
      </div>
    </fieldset>
  );
}
