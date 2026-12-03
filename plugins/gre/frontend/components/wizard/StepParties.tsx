import { AUTHORIZATION_ENTITY_OPTIONS } from "../../form/catalogs";
import type { DespatchFormState, GreFormIssue } from "../../types";
import { SelectField, TextField } from "../FormField";
import { PartyFields } from "../PartyFields";
import { errorFor } from "./shared";

export function StepParties({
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
      <TextField
        id="gre-issuer-name"
        label="Nombre o razón social del emisor"
        required
        value={form.issuerName}
        onChange={(event) => onChange({ ...form, issuerName: event.target.value })}
        error={errorFor(issues, "issuerName")}
        hint="El RUC del emisor lo resuelve el backend desde el certificado configurado."
      />

      <PartyFields
        idPrefix="recipient"
        legend="Destinatario"
        party={form.recipient}
        onChange={(recipient) => onChange({ ...form, recipient })}
        issues={issues}
        required
        hint="Obligatorio para las guías 09 y 31."
      />

      <PartyFields
        idPrefix="sender"
        legend={isTransportista ? "Remitente (obligatorio para 31)" : "Remitente (opcional para 09)"}
        party={form.sender}
        onChange={(sender) => onChange({ ...form, sender })}
        issues={issues}
        required={isTransportista}
        hint={
          isTransportista
            ? "La guía 31 exige RUC (tipo 6) de 11 dígitos del remitente."
            : "Déjalo vacío si la guía 09 no informa remitente adicional."
        }
      />

      <fieldset className="space-y-3 rounded-lg border border-border p-4">
        <legend className="px-1 text-sm font-semibold text-foreground">
          Transportista / autorización
        </legend>
        <p className="text-xs text-muted-foreground">
          Datos de autorización del transportista. No se solicitan credenciales ni
          certificados en este formulario.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <TextField
            id="gre-carrier-mtc"
            label="Código MTC"
            value={form.carrier.mtc}
            onChange={(event) =>
              onChange({ ...form, carrier: { ...form.carrier, mtc: event.target.value } })
            }
            error={errorFor(issues, "carrier.mtc")}
          />
          <TextField
            id="gre-carrier-authorization"
            label="Autorización"
            value={form.carrier.authorization}
            onChange={(event) =>
              onChange({
                ...form,
                carrier: { ...form.carrier, authorization: event.target.value },
              })
            }
            error={errorFor(issues, "carrier.authorization")}
          />
          <SelectField
            id="gre-carrier-entity"
            label="Entidad autorizante"
            value={form.carrier.authorizationEntity}
            onChange={(value) =>
              onChange({
                ...form,
                carrier: { ...form.carrier, authorizationEntity: value },
              })
            }
            options={AUTHORIZATION_ENTITY_OPTIONS}
            placeholder="Sin entidad"
            hint="Código D-37 de 2 caracteres."
            error={errorFor(issues, "carrier.authorizationEntity")}
          />
        </div>
      </fieldset>
    </div>
  );
}
