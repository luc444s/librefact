import { Button } from "@systutor/shell/ui/button";

import { emptyDriver, emptyVehicle } from "../../form/state";
import type { DespatchFormState, GreFormIssue } from "../../types";
import { DriverFields } from "../DriverFields";
import { VehicleFields } from "../VehicleFields";
import { removeAt, replaceAt } from "./shared";

export function StepFleet({
  form,
  onChange,
  issues,
}: {
  form: DespatchFormState;
  onChange: (next: DespatchFormState) => void;
  issues: GreFormIssue[];
}) {
  const isTransportista = form.documentType === "31";
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">
        La guía {form.documentType} requiere vehículo y conductor principal
        {isTransportista ? "" : " solo si se informan datos de transporte"}; admite
        hasta dos vehículos y dos conductores secundarios.
      </p>

      <VehicleFields
        idPrefix="vehicle"
        label="Vehículo principal"
        vehicle={form.vehicle}
        onChange={(vehicle) => onChange({ ...form, vehicle })}
        issues={issues}
      />

      <div className="space-y-3">
        {form.secondaryVehicles.map((vehicle, index) => (
          <div key={`secondary-vehicle-${index}`} className="space-y-2">
            <VehicleFields
              idPrefix={`secondaryVehicles.${index}`}
              label={`Vehículo secundario ${index + 1}`}
              vehicle={vehicle}
              onChange={(next) =>
                onChange({ ...form, secondaryVehicles: replaceAt(form.secondaryVehicles, index, next) })
              }
              issues={issues}
            />
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                onChange({ ...form, secondaryVehicles: removeAt(form.secondaryVehicles, index) })
              }
            >
              Quitar vehículo secundario
            </Button>
          </div>
        ))}
        {form.secondaryVehicles.length < 2 ? (
          <Button
            type="button"
            variant="secondary"
            onClick={() =>
              onChange({
                ...form,
                secondaryVehicles: [...form.secondaryVehicles, emptyVehicle()],
              })
            }
          >
            Agregar vehículo secundario
          </Button>
        ) : null}
      </div>

      <DriverFields
        idPrefix="driver"
        label="Conductor principal"
        driver={form.driver}
        onChange={(driver) => onChange({ ...form, driver })}
        issues={issues}
      />

      <div className="space-y-3">
        {form.secondaryDrivers.map((driver, index) => (
          <div key={`secondary-driver-${index}`} className="space-y-2">
            <DriverFields
              idPrefix={`secondaryDrivers.${index}`}
              label={`Conductor secundario ${index + 1}`}
              driver={driver}
              onChange={(next) =>
                onChange({ ...form, secondaryDrivers: replaceAt(form.secondaryDrivers, index, next) })
              }
              issues={issues}
            />
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                onChange({ ...form, secondaryDrivers: removeAt(form.secondaryDrivers, index) })
              }
            >
              Quitar conductor secundario
            </Button>
          </div>
        ))}
        {form.secondaryDrivers.length < 2 ? (
          <Button
            type="button"
            variant="secondary"
            onClick={() =>
              onChange({
                ...form,
                secondaryDrivers: [...form.secondaryDrivers, emptyDriver()],
              })
            }
          >
            Agregar conductor secundario
          </Button>
        ) : null}
      </div>
    </div>
  );
}
