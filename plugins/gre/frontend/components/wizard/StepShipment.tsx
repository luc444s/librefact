import {
  TRANSFER_CODE_OPTIONS,
  TRANSFER_MODE_OPTIONS,
  WEIGHT_UNIT_OPTIONS,
} from "../../form/catalogs";
import type { DespatchFormState, GreFormIssue } from "../../types";
import { DirectionFields } from "../DirectionFields";
import { SelectField, TextField } from "../FormField";
import { errorFor } from "./shared";

export function StepShipment({
  form,
  onChange,
  issues,
}: {
  form: DespatchFormState;
  onChange: (next: DespatchFormState) => void;
  issues: GreFormIssue[];
}) {
  const shipment = form.shipment;
  const updateShipment = (patch: Partial<DespatchFormState["shipment"]>) =>
    onChange({ ...form, shipment: { ...shipment, ...patch } });

  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-3">
        <SelectField
          id="gre-transfer-code"
          label="Motivo de traslado"
          required
          value={shipment.transferCode}
          onChange={(value) => updateShipment({ transferCode: value })}
          options={TRANSFER_CODE_OPTIONS}
          error={errorFor(issues, "shipment.transferCode")}
        />
        <SelectField
          id="gre-transfer-mode"
          label="Modalidad de traslado"
          required
          value={shipment.transferMode}
          onChange={(value) => updateShipment({ transferMode: value })}
          options={TRANSFER_MODE_OPTIONS}
          error={errorFor(issues, "shipment.transferMode")}
        />
        <TextField
          id="gre-transfer-date"
          label="Inicio del traslado"
          type="date"
          required
          value={shipment.transferDate}
          onChange={(event) => updateShipment({ transferDate: event.target.value })}
          error={errorFor(issues, "shipment.transferDate")}
        />
        <TextField
          id="gre-weight-total"
          label="Peso total"
          inputMode="decimal"
          required
          value={shipment.weightTotal}
          onChange={(event) => updateShipment({ weightTotal: event.target.value })}
          error={errorFor(issues, "shipment.weightTotal")}
        />
        <SelectField
          id="gre-weight-unit"
          label="Unidad de peso"
          required
          value={shipment.weightUnit}
          onChange={(value) => updateShipment({ weightUnit: value })}
          options={WEIGHT_UNIT_OPTIONS}
          error={errorFor(issues, "shipment.weightUnit")}
        />
        <TextField
          id="gre-packages"
          label="Bultos (opcional)"
          inputMode="numeric"
          value={shipment.packages}
          onChange={(event) => updateShipment({ packages: event.target.value })}
          error={errorFor(issues, "shipment.packages")}
        />
        <TextField
          id="gre-delivery-date"
          label="Fecha de entrega (opcional)"
          type="date"
          value={shipment.deliveryDate}
          onChange={(event) => updateShipment({ deliveryDate: event.target.value })}
          error={errorFor(issues, "shipment.deliveryDate")}
        />
        <TextField
          id="gre-weight-support"
          label="Sustento de peso (opcional)"
          value={shipment.weightSupport}
          onChange={(event) => updateShipment({ weightSupport: event.target.value })}
          error={errorFor(issues, "shipment.weightSupport")}
        />
        <TextField
          id="gre-shipment-description"
          label="Descripción del traslado (opcional)"
          value={shipment.description}
          onChange={(event) => updateShipment({ description: event.target.value })}
          error={errorFor(issues, "shipment.description")}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <DirectionFields
          idPrefix="shipment-departure"
          legend="Punto de partida"
          direction={shipment.departure}
          onChange={(departure) => updateShipment({ departure })}
          issues={issues}
          showIssuerRuc
        />
        <DirectionFields
          idPrefix="shipment-arrival"
          legend="Punto de llegada"
          direction={shipment.arrival}
          onChange={(arrival) => updateShipment({ arrival })}
          issues={issues}
        />
      </div>
    </div>
  );
}
