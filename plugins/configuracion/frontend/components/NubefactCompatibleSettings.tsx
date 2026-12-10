import { useEffect, useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Input } from "@systutor/shell/ui/input";

import {
  configuracionKeys,
  createNubefactCredential,
  deleteNubefactIntegration,
  getCertificate,
  getNubefactCredentials,
  getFiscalEnvironment,
  revokeNubefactCredential,
} from "../api";
import type { NubefactEnvironment } from "../types";

export function NubefactCompatibleSettings() {
  const queryClient = useQueryClient();
  const [ruc, setRuc] = useState("");
  const fiscalQuery = useQuery({ queryKey: configuracionKeys.fiscalEnvironment, queryFn: getFiscalEnvironment });
  const environment: NubefactEnvironment = fiscalQuery.data?.environment ?? "BETA";
  const [label, setLabel] = useState("");
  const [rateLimit, setRateLimit] = useState("60");
  const [newToken, setNewToken] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isDeleteConfirmOpen, setIsDeleteConfirmOpen] = useState(false);
  const [page, setPage] = useState(1);

  const credentialsQuery = useQuery({
    queryKey: configuracionKeys.nubefactCredentials(page),
    queryFn: () => getNubefactCredentials(page),
  });

  const certificateQuery = useQuery({
    queryKey: configuracionKeys.certificate,
    queryFn: getCertificate,
  });

  const certificateRuc = certificateQuery.data?.ruc?.trim() ?? "";

  useEffect(() => {
    if (certificateRuc) {
      setRuc(certificateRuc);
    }
  }, [certificateRuc]);

  const createMutation = useMutation({
    mutationFn: createNubefactCredential,
    onSuccess: async (created) => {
      setNewToken(created.token);
      setError(null);
      setPage(1);
      await queryClient.invalidateQueries({ queryKey: ["configuracion", "nubefact-compatible"] });
    },
    onError: (cause: Error) => setError(cause.message),
  });

  const revokeMutation = useMutation({
    mutationFn: revokeNubefactCredential,
    onSuccess: async () => {
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["configuracion", "nubefact-compatible"] });
    },
    onError: (cause: Error) => setError(cause.message),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteNubefactIntegration,
    onSuccess: async () => {
      setError(null);
      setNewToken(null);
      setIsDeleteConfirmOpen(false);
      setPage(1);
      await queryClient.invalidateQueries({ queryKey: ["configuracion", "nubefact-compatible"] });
    },
    onError: (cause: Error) => setError(cause.message),
  });

  const state = credentialsQuery.data;
  const integration = state?.integration;
  const publicUrl = integration && typeof window !== "undefined"
    ? `${window.location.origin}/api/v1/${integration.integration_uuid}`
    : integration ? `/api/v1/${integration.integration_uuid}` : null;

  function generateToken() {
    const effectiveRuc = integration?.issuer_ruc ?? (certificateRuc || ruc.trim());
    const effectiveRate = integration?.rate_limit_per_minute ?? Number(rateLimit);
    if (!/^\d{11}$/.test(effectiveRuc)) {
      setError("El RUC emisor debe tener 11 dígitos.");
      return;
    }
    if (!Number.isInteger(effectiveRate) || effectiveRate < 1 || effectiveRate > 10000) {
      setError("El límite debe estar entre 1 y 10000 solicitudes por minuto.");
      return;
    }
    setError(null);
    setNewToken(null);
    createMutation.mutate({
      issuer_ruc: effectiveRuc,
      environment: integration?.environment ?? environment,
      label: label.trim() || null,
      rate_limit_per_minute: effectiveRate,
    });
  }

  function removeIntegration() {
    setError(null);
    setIsDeleteConfirmOpen(true);
  }

  async function copy(name: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(name);
      window.setTimeout(() => setCopied((current) => current === name ? null : current), 1800);
    } catch {
      setError("No se pudo copiar al portapapeles.");
    }
  }

  return (
    <div className="space-y-5">
      {credentialsQuery.error ? <Alert title="No se pudo cargar la integración">{credentialsQuery.error.message}</Alert> : null}
      {error ? <Alert title="API Nubefact-compatible">{error}</Alert> : null}
      {newToken ? (
        <Alert title="Guarda este token ahora">
          <div className="space-y-2">
            <p>Por seguridad no volverá a mostrarse.</p>
            <div className="flex items-center gap-2">
              <code className="min-w-0 flex-1 break-all rounded bg-muted p-2 text-xs">{newToken}</code>
              <Button type="button" variant="secondary" onClick={() => copy("token", newToken)}>
                {copied === "token" ? "Copiado" : "Copiar"}
              </Button>
            </div>
          </div>
        </Alert>
      ) : null}

      <section className="space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-sm">
        <div>
          <h3 className="text-lg font-semibold text-foreground">API Nubefact-compatible</h3>
          <p className="text-sm text-muted-foreground">
            Conecta sistemas externos cambiando únicamente su ruta y token Nubefact.
          </p>
        </div>

        {credentialsQuery.isLoading ? <p className="text-sm text-muted-foreground">Cargando…</p> : integration ? (
          <div className="space-y-4">
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <div><dt className="text-xs uppercase text-muted-foreground">RUC</dt><dd>{integration.issuer_ruc}</dd></div>
              <div><dt className="text-xs uppercase text-muted-foreground">Entorno</dt><dd>{integration.environment}</dd></div>
              <div><dt className="text-xs uppercase text-muted-foreground">Límite</dt><dd>{integration.rate_limit_per_minute}/min</dd></div>
            </dl>
            {publicUrl ? (
              <div>
                <p className="mb-1 text-xs uppercase text-muted-foreground">Ruta de integración</p>
                <div className="flex items-center gap-2">
                  <code className="min-w-0 flex-1 break-all rounded bg-muted p-2 text-xs">{publicUrl}</code>
                  <Button type="button" variant="secondary" onClick={() => copy("url", publicUrl)}>
                    {copied === "url" ? "Copiada" : "Copiar"}
                  </Button>
                </div>
              </div>
            ) : null}
            <div className="flex justify-end border-t border-border pt-4">
              <Button
                type="button"
                variant="secondary"
                disabled={deleteMutation.isPending}
                onClick={removeIntegration}
              >
                {deleteMutation.isPending ? "Eliminando…" : "Eliminar integración"}
              </Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="space-y-1 text-sm">
              <span>RUC emisor</span>
              {certificateRuc ? (
                <>
                  <Input
                    value={certificateRuc}
                    readOnly
                    aria-label="RUC emisor tomado del certificado SUNAT"
                  />
                  <span className="block text-xs text-muted-foreground">
                    Tomado automáticamente del certificado SUNAT configurado.
                  </span>
                </>
              ) : (
                <>
                  <Input
                    value={ruc}
                    onChange={(event) => setRuc(event.target.value)}
                    maxLength={11}
                    inputMode="numeric"
                    placeholder="11 dígitos"
                  />
                  <span className="block text-xs text-muted-foreground">
                    {certificateQuery.isLoading
                      ? "Buscando el RUC del certificado…"
                      : certificateQuery.error
                        ? "No se pudo leer el certificado; ingresa el RUC manualmente."
                        : "No hay certificado configurado; ingresa el RUC manualmente."}
                  </span>
                </>
              )}
            </label>
            <div className="space-y-1 text-sm"><span>Entorno fiscal</span><p className="rounded border border-border p-2 font-medium">{environment}</p></div>
            <label className="space-y-1 text-sm">
              <span>Límite por minuto</span>
              <Input value={rateLimit} onChange={(event) => setRateLimit(event.target.value)} inputMode="numeric" />
            </label>
          </div>
        )}

        <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-end sm:justify-between">
          <label className="w-full max-w-sm space-y-1 text-sm">
            <span>Etiqueta del nuevo token (opcional)</span>
            <Input value={label} onChange={(event) => setLabel(event.target.value)} placeholder="ERP producción" maxLength={100} />
          </label>
          <Button
            type="button"
            disabled={createMutation.isPending || (!integration && certificateQuery.isLoading)}
            onClick={generateToken}
          >
            {createMutation.isPending ? "Generando…" : integration ? "Rotar / generar token" : "Crear integración y token"}
          </Button>
        </div>
      </section>

      {state?.tokens.length ? (
        <section className="rounded-2xl border border-border bg-surface p-5 shadow-sm">
          <h3 className="font-semibold text-foreground">Tokens</h3>
          <div className="mt-3 divide-y divide-border">
            {state.tokens.map((token) => (
              <div key={token.token_id} className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-sm">
                  <p className="font-medium">{token.label || "Sin etiqueta"} · <code>{token.selector}…</code></p>
                  <p className="text-xs text-muted-foreground">
                    Creado {new Date(token.created_at).toLocaleString()}
                    {token.last_used_at ? ` · Último uso ${new Date(token.last_used_at).toLocaleString()}` : " · Sin uso"}
                  </p>
                </div>
                {token.revoked_at ? (
                  <span className="text-xs font-medium text-muted-foreground">Revocado</span>
                ) : (
                  <Button type="button" variant="secondary" disabled={revokeMutation.isPending} onClick={() => revokeMutation.mutate(token.token_id)}>
                    Revocar
                  </Button>
                )}
              </div>
            ))}
          </div>
          {state.pagination.total_pages > 1 ? (
            <div className="mt-4 flex items-center justify-between border-t border-border pt-4">
              <Button
                type="button"
                variant="secondary"
                disabled={state.pagination.page <= 1 || credentialsQuery.isFetching}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
              >
                Anterior
              </Button>
              <span className="text-sm text-muted-foreground">
                Página {state.pagination.page} de {state.pagination.total_pages} · {state.pagination.total} tokens
              </span>
              <Button
                type="button"
                variant="secondary"
                disabled={state.pagination.page >= state.pagination.total_pages || credentialsQuery.isFetching}
                onClick={() => setPage((current) => current + 1)}
              >
                Siguiente
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}

      <Dialog
        open={isDeleteConfirmOpen}
        title="Eliminar integración Nubefact-compatible"
        description="Se eliminarán la integración y todos sus tokens."
        onClose={() => {
          if (!deleteMutation.isPending) setIsDeleteConfirmOpen(false);
        }}
        maxWidthClassName="max-w-xl"
        actions={
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={deleteMutation.isPending}
              onClick={() => setIsDeleteConfirmOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate()}
            >
              {deleteMutation.isPending ? "Eliminando…" : "Eliminar integración"}
            </Button>
          </div>
        }
      >
        <p className="text-sm">
          Esta acción no se puede deshacer. Los sistemas externos dejarán de poder
          autenticarse con esta integración.
        </p>
        {error ? <Alert title="API Nubefact-compatible">{error}</Alert> : null}
      </Dialog>
    </div>
  );
}
