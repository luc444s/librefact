import type { DirectionInput, GreFormIssue } from "../types";
import { TextField } from "./FormField";
import { errorFor } from "./wizard/shared";

export function DirectionFields({
  idPrefix,
  legend,
  direction,
  onChange,
  issues,
  showIssuerRuc,
}: {
  idPrefix: string;
  legend: string;
  direction: DirectionInput;
  onChange: (direction: DirectionInput) => void;
  issues: GreFormIssue[];
  showIssuerRuc?: boolean;
}) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-border p-4">
      <legend className="px-1 text-sm font-semibold text-foreground">{legend}</legend>
      <div className="grid gap-3 md:grid-cols-2">
        <TextField
          id={`${idPrefix}-ubigeo`}
          label="Ubigeo"
          required
          inputMode="numeric"
          maxLength={6}
          value={direction.ubigeo}
          onChange={(event) => onChange({ ...direction, ubigeo: event.target.value })}
          error={errorFor(issues, `${idPrefix}.ubigeo`)}
          hint="6 dígitos, catálogo de ubigeos SUNAT."
        />
        <TextField
          id={`${idPrefix}-address`}
          label="Dirección"
          value={direction.address}
          onChange={(event) => onChange({ ...direction, address: event.target.value })}
          error={errorFor(issues, `${idPrefix}.address`)}
        />
        <TextField
          id={`${idPrefix}-cod-local`}
          label="Código de local"
          value={direction.codLocal}
          onChange={(event) => onChange({ ...direction, codLocal: event.target.value })}
          error={errorFor(issues, `${idPrefix}.codLocal`)}
        />
        {showIssuerRuc ? (
          <TextField
            id={`${idPrefix}-issuer-ruc`}
            label="RUC del establecimiento"
            inputMode="numeric"
            maxLength={11}
            value={direction.issuerRuc}
            onChange={(event) => onChange({ ...direction, issuerRuc: event.target.value })}
            error={errorFor(issues, `${idPrefix}.issuerRuc`)}
          />
        ) : null}
        <TextField
          id={`${idPrefix}-latitude`}
          label="Latitud (opcional)"
          inputMode="decimal"
          value={direction.latitude}
          onChange={(event) => onChange({ ...direction, latitude: event.target.value })}
          error={errorFor(issues, `${idPrefix}.latitude`)}
          hint="Opcional. Si la informas, completa también la longitud."
        />
        <TextField
          id={`${idPrefix}-longitude`}
          label="Longitud (opcional)"
          inputMode="decimal"
          value={direction.longitude}
          onChange={(event) => onChange({ ...direction, longitude: event.target.value })}
          error={errorFor(issues, `${idPrefix}.longitude`)}
        />
      </div>
    </fieldset>
  );
}
