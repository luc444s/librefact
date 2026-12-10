import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Select } from "@systutor/shell/ui/select";
import { configuracionKeys, getFiscalEnvironment, saveFiscalEnvironment } from "../api";
import type { GreCredentialEnvironment } from "../types";

export function FiscalEnvironmentSettings() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: configuracionKeys.fiscalEnvironment, queryFn: getFiscalEnvironment });
  const [selected, setSelected] = useState<GreCredentialEnvironment | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const mutation = useMutation({
    mutationFn: () => saveFiscalEnvironment(selected ?? query.data?.environment ?? "BETA", confirmed),
    onSuccess: async () => {
      setConfirmed(false);
      await client.invalidateQueries({ queryKey: configuracionKeys.fiscalEnvironment });
      await client.invalidateQueries({ queryKey: ["configuracion", "nubefact-compatible"] });
    },
  });
  const value = selected ?? query.data?.environment ?? "BETA";
  const endpoints = query.data?.endpoints?.[value] ?? {
    emission: query.data?.endpoint ?? "—",
    consult: query.data?.consult_endpoint ?? "—",
  };
  const productionBlocked =
    value === "PRODUCTION" && query.data?.production_allowed === false;
  return <div className="space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-sm">
    <div><h3 className="text-lg font-semibold">Entorno fiscal</h3><p className="text-sm text-muted-foreground">Fuente única para facturación, GRE y API Nubefact-compatible.</p></div>
    {query.error ? <Alert title="No se pudo leer el entorno">{query.error.message}</Alert> : null}
    {mutation.error ? <Alert title="No se pudo guardar">{mutation.error.message}</Alert> : null}
    {productionBlocked ? <Alert title="Producción no habilitada en el despliegue">Falta <code>LIBREFACT_ALLOW_PRODUCTION=1</code> en el servidor. Sin eso, guardar Producción devuelve 403.</Alert> : null}
    <Select value={value} onChange={(next) => { setSelected(next as GreCredentialEnvironment); setConfirmed(false); }} options={[{ value: "BETA", label: "Beta" }, { value: "PRODUCTION", label: "Producción SUNAT" }]} />
    {value === "PRODUCTION" ? <label className="flex gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} /> Confirmo explícitamente que los documentos nuevos se enviarán a SUNAT Producción.</label> : null}
    <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4"><div><dt className="text-muted-foreground">Endpoint emisión</dt><dd className="break-all">{endpoints.emission}</dd></div><div><dt className="text-muted-foreground">Endpoint consulta CDR</dt><dd className="break-all">{endpoints.consult}</dd></div><div><dt className="text-muted-foreground">Certificado</dt><dd>{query.data?.certificate_configured ? "Configurado" : "Pendiente"}</dd></div><div><dt className="text-muted-foreground">Credenciales GRE</dt><dd>{query.data?.gre_credentials_configured ? "Configuradas" : "Pendientes"}</dd></div></dl>
    <Button type="button" disabled={mutation.isPending || productionBlocked || (value === "PRODUCTION" && !confirmed)} onClick={() => mutation.mutate()}>{mutation.isPending ? "Guardando…" : "Guardar entorno"}</Button>
  </div>;
}
