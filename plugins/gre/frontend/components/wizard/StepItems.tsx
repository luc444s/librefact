import { Button } from "@systutor/shell/ui/button";

import { ITEM_UNIT_OPTIONS } from "../../form/catalogs";
import { emptyItem } from "../../form/state";
import type { DespatchFormState, GreFormIssue } from "../../types";
import { CheckboxField, SelectField, TextField } from "../FormField";
import { errorFor, removeAt, replaceAt } from "./shared";

export function StepItems({
  form,
  onChange,
  issues,
}: {
  form: DespatchFormState;
  onChange: (next: DespatchFormState) => void;
  issues: GreFormIssue[];
}) {
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">
        Registra uno o más bienes. El GTIN, código SUNAT, partida e indicador
        normalizado son opcionales; la partida es obligatoria cuando el bien es
        normalizado.
      </p>

      {form.items.map((item, index) => {
        const prefix = `items.${index}`;
        return (
          <fieldset key={`item-${index}`} className="space-y-3 rounded-lg border border-border p-4">
            <legend className="px-1 text-sm font-semibold text-foreground">
              Bien {index + 1}
            </legend>
            <div className="grid gap-3 md:grid-cols-2">
              <TextField
                id={`${prefix}-code`}
                label="Código"
                required
                value={item.code}
                onChange={(event) =>
                  onChange({ ...form, items: replaceAt(form.items, index, { ...item, code: event.target.value }) })
                }
                error={errorFor(issues, `${prefix}.code`)}
              />
              <TextField
                id={`${prefix}-description`}
                label="Descripción"
                required
                value={item.description}
                onChange={(event) =>
                  onChange({
                    ...form,
                    items: replaceAt(form.items, index, { ...item, description: event.target.value }),
                  })
                }
                error={errorFor(issues, `${prefix}.description`)}
              />
              <TextField
                id={`${prefix}-quantity`}
                label="Cantidad"
                inputMode="decimal"
                required
                value={item.quantity}
                onChange={(event) =>
                  onChange({
                    ...form,
                    items: replaceAt(form.items, index, { ...item, quantity: event.target.value }),
                  })
                }
                error={errorFor(issues, `${prefix}.quantity`)}
              />
              <SelectField
                id={`${prefix}-unit`}
                label="Unidad"
                required
                value={item.unit}
                onChange={(unit) =>
                  onChange({ ...form, items: replaceAt(form.items, index, { ...item, unit }) })
                }
                options={ITEM_UNIT_OPTIONS}
                error={errorFor(issues, `${prefix}.unit`)}
              />
              <TextField
                id={`${prefix}-gtin`}
                label="GTIN (opcional)"
                inputMode="numeric"
                value={item.gtin}
                onChange={(event) =>
                  onChange({ ...form, items: replaceAt(form.items, index, { ...item, gtin: event.target.value }) })
                }
                error={errorFor(issues, `${prefix}.gtin`)}
                hint="8 a 14 dígitos."
              />
              <TextField
                id={`${prefix}-sunat-code`}
                label="Código SUNAT (opcional)"
                value={item.sunatCode}
                onChange={(event) =>
                  onChange({
                    ...form,
                    items: replaceAt(form.items, index, { ...item, sunatCode: event.target.value }),
                  })
                }
                error={errorFor(issues, `${prefix}.sunatCode`)}
              />
              <TextField
                id={`${prefix}-tariff-code`}
                label="Partida arancelaria (opcional)"
                inputMode="numeric"
                maxLength={10}
                value={item.tariffCode}
                onChange={(event) =>
                  onChange({
                    ...form,
                    items: replaceAt(form.items, index, { ...item, tariffCode: event.target.value }),
                  })
                }
                error={errorFor(issues, `${prefix}.tariffCode`)}
                hint="10 dígitos si el bien es normalizado."
              />
              <div className="flex items-end pb-2">
                <CheckboxField
                  id={`${prefix}-normalized`}
                  label="Bien normalizado"
                  checked={item.normalizedGood}
                  onChange={(event) =>
                    onChange({
                      ...form,
                      items: replaceAt(form.items, index, {
                        ...item,
                        normalizedGood: event.target.checked,
                      }),
                    })
                  }
                />
              </div>
            </div>
            {form.items.length > 1 ? (
              <Button
                type="button"
                variant="secondary"
                onClick={() => onChange({ ...form, items: removeAt(form.items, index) })}
              >
                Quitar bien
              </Button>
            ) : null}
          </fieldset>
        );
      })}

      <Button
        type="button"
        variant="secondary"
        onClick={() => onChange({ ...form, items: [...form.items, emptyItem()] })}
      >
        Agregar bien
      </Button>
    </div>
  );
}
