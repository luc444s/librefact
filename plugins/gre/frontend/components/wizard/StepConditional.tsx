import { Button } from "@systutor/shell/ui/button";

import {
  GRE31_INDICATORS,
  RELATED_DOCUMENT_TYPE_OPTIONS,
} from "../../form/catalogs";
import { emptyRelatedDocument } from "../../form/state";
import type { DespatchFormState, GreFormIssue } from "../../types";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../FormField";
import { PartyFields } from "../PartyFields";
import { errorFor, removeAt, replaceAt } from "./shared";

export function StepConditional({
  form,
  onChange,
  issues,
}: {
  form: DespatchFormState;
  onChange: (next: DespatchFormState) => void;
  issues: GreFormIssue[];
}) {
  const indicators = form.shipment.indicators;

  function toggleIndicator(value: string) {
    onChange({
      ...form,
      shipment: {
        ...form.shipment,
        indicators: indicators.includes(value)
          ? indicators.filter((indicator) => indicator !== value)
          : [...indicators, value],
      },
    });
  }

  return (
    <div className="space-y-5">
      <fieldset className="space-y-3 rounded-lg border border-border p-4">
        <legend className="px-1 text-sm font-semibold text-foreground">
          Documentos relacionados (opcional)
        </legend>
        {form.relatedDocuments.length === 0 ? (
          <p className="text-sm text-muted-foreground">Sin documentos relacionados.</p>
        ) : null}
        {form.relatedDocuments.map((document, index) => {
          const prefix = `relatedDocuments.${index}`;
          return (
            <div key={prefix} className="grid gap-3 rounded-md border border-dashed border-border p-3 md:grid-cols-4">
              <SelectField
                id={`${prefix}-type`}
                label="Tipo"
                value={document.type}
                onChange={(type) =>
                  onChange({
                    ...form,
                    relatedDocuments: replaceAt(form.relatedDocuments, index, { ...document, type }),
                  })
                }
                options={RELATED_DOCUMENT_TYPE_OPTIONS}
                error={errorFor(issues, `${prefix}.type`)}
              />
              <TextField
                id={`${prefix}-number`}
                label="Número"
                value={document.number}
                onChange={(event) =>
                  onChange({
                    ...form,
                    relatedDocuments: replaceAt(form.relatedDocuments, index, {
                      ...document,
                      number: event.target.value,
                    }),
                  })
                }
                error={errorFor(issues, `${prefix}.number`)}
              />
              <TextField
                id={`${prefix}-description`}
                label="Descripción"
                value={document.typeDescription}
                onChange={(event) =>
                  onChange({
                    ...form,
                    relatedDocuments: replaceAt(form.relatedDocuments, index, {
                      ...document,
                      typeDescription: event.target.value,
                    }),
                  })
                }
              />
              <div className="space-y-2">
                <TextField
                  id={`${prefix}-issuer-ruc`}
                  label="RUC emisor"
                  inputMode="numeric"
                  maxLength={11}
                  value={document.issuerRuc}
                  onChange={(event) =>
                    onChange({
                      ...form,
                      relatedDocuments: replaceAt(form.relatedDocuments, index, {
                        ...document,
                        issuerRuc: event.target.value,
                      }),
                    })
                  }
                  error={errorFor(issues, `${prefix}.issuerRuc`)}
                />
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() =>
                    onChange({
                      ...form,
                      relatedDocuments: removeAt(form.relatedDocuments, index),
                    })
                  }
                >
                  Quitar
                </Button>
              </div>
            </div>
          );
        })}
        <Button
          type="button"
          variant="secondary"
          onClick={() =>
            onChange({
              ...form,
              relatedDocuments: [...form.relatedDocuments, emptyRelatedDocument()],
            })
          }
        >
          Agregar documento relacionado
        </Button>
      </fieldset>

      <PartyFields
        idPrefix="subcontractor"
        legend="Subcontratador (opcional)"
        party={form.subcontractor}
        onChange={(subcontractor) => onChange({ ...form, subcontractor })}
        issues={issues}
        hint="Obligatorio si marcas el indicador de transporte subcontratado."
      />

      <PartyFields
        idPrefix="payer"
        legend="Pagador del flete (opcional)"
        party={form.payer}
        onChange={(payer) => onChange({ ...form, payer })}
        issues={issues}
        hint="Obligatorio si el pagador del flete es un tercero."
      />

      <fieldset className="space-y-3 rounded-lg border border-border p-4">
        <legend className="px-1 text-sm font-semibold text-foreground">
          Indicadores de traslado
        </legend>
        {form.documentType === "31" ? (
          <div className="grid gap-2 md:grid-cols-2">
            {GRE31_INDICATORS.map((indicator) => (
              <CheckboxField
                key={indicator.value}
                id={`gre-indicator-${indicator.value}`}
                label={indicator.label}
                checked={indicators.includes(indicator.value)}
                onChange={() => toggleIndicator(indicator.value)}
              />
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            Los indicadores de traslado aplican solo a la guía 31.
          </p>
        )}
        {errorFor(issues, "shipment.indicators") ? (
          <p role="alert" className="text-xs font-medium text-destructive">
            {errorFor(issues, "shipment.indicators")}
          </p>
        ) : null}
      </fieldset>

      <TextAreaField
        id="gre-annotation"
        label="Anotación (opcional)"
        value={form.annotation}
        onChange={(event) => onChange({ ...form, annotation: event.target.value })}
        error={errorFor(issues, "annotation")}
        hint="Entre 3 y 500 caracteres si la informas."
        rows={3}
      />

      <TextAreaField
        id="gre-note"
        label="Nota interna (opcional)"
        value={form.note}
        onChange={(event) => onChange({ ...form, note: event.target.value })}
        error={errorFor(issues, "note")}
        hint="No se envía a SUNAT. Máximo 250 caracteres."
        rows={2}
      />
    </div>
  );
}
