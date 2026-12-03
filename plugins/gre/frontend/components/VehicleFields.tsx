import { AUTHORIZATION_ENTITY_OPTIONS } from "../form/catalogs";
import type { GreFormIssue, VehicleInput } from "../types";
import { SelectField, TextField } from "./FormField";
import { errorFor } from "./wizard/shared";

export function VehicleFields({
  idPrefix,
  vehicle,
  onChange,
  issues,
  label,
}: {
  idPrefix: string;
  vehicle: VehicleInput;
  onChange: (vehicle: VehicleInput) => void;
  issues: GreFormIssue[];
  label: string;
}) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-border p-4">
      <legend className="px-1 text-sm font-semibold text-foreground">{label}</legend>
      <div className="grid gap-3 md:grid-cols-2">
        <TextField
          id={`${idPrefix}-plate`}
          label="Placa"
          required
          maxLength={8}
          value={vehicle.plate}
          onChange={(event) => onChange({ ...vehicle, plate: event.target.value.toUpperCase() })}
          error={errorFor(issues, `${idPrefix}.plate`)}
          hint="6 a 8 caracteres alfanuméricos."
        />
        <TextField
          id={`${idPrefix}-circulation`}
          label="Certificado de circulación"
          value={vehicle.circulation}
          onChange={(event) => onChange({ ...vehicle, circulation: event.target.value })}
          error={errorFor(issues, `${idPrefix}.circulation`)}
        />
        <TextField
          id={`${idPrefix}-authorization`}
          label="Autorización"
          value={vehicle.authorization}
          onChange={(event) => onChange({ ...vehicle, authorization: event.target.value })}
          error={errorFor(issues, `${idPrefix}.authorization`)}
        />
        <SelectField
          id={`${idPrefix}-authorization-entity`}
          label="Entidad autorizante"
          value={vehicle.authorizationEntity}
          onChange={(value) => onChange({ ...vehicle, authorizationEntity: value })}
          options={AUTHORIZATION_ENTITY_OPTIONS}
          placeholder="Sin entidad"
          hint="Código D-37 de 2 caracteres."
          error={errorFor(issues, `${idPrefix}.authorizationEntity`)}
        />
      </div>
    </fieldset>
  );
}
