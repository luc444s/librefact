import { useState } from "react";

import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Input } from "@systutor/shell/ui/input";
import { Select } from "@systutor/shell/ui/select";

import {
  configuracionKeys,
  deleteGreCredentials,
  getGreCredentials,
  saveGreCredentials,
  verifyGreCredentials,
} from "../api";
import type { GreCredentialEnvironment, GreCredentialVerification } from "../types";

const SUNAT_PORTAL_URL = "https://e-menu.sunat.gob.pe";
const APP_NAME = "SYSTUTOR";

const ENVIRONMENTS: Array<{ value: GreCredentialEnvironment; label: string }> = [
  { value: "BETA", label: "Beta (sandbox Nubefact)" },
  { value: "PRODUCTION", label: "Producción SUNAT" },
];

function verificationMessage(verification: GreCredentialVerification): string {
  if (verification.status === "READY") {
    const expiry = verification.expires_at
      ? ` Token válido hasta ${new Date(verification.expires_at).toLocaleString()}.`
      : "";
    return `SUNAT validó las credenciales correctamente.${expiry}`;
  }
  return `SUNAT no pudo validar las credenciales (${verification.code}).`;
}

export function GreCredentialSettings() {
  const queryClient = useQueryClient();
  const canManage = useAuthStore((state) =>
    (state.permissions ?? []).includes("configuracion.gre_credentials.manage"),
  );
  const [environment, setEnvironment] = useState<GreCredentialEnvironment>("BETA");
  const [connectionOpen, setConnectionOpen] = useState(false);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [showSecret, setShowSecret] = useState(false);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const metadataQuery = useQuery({
    queryKey: configuracionKeys.greCredentials(environment),
    queryFn: () => getGreCredentials(environment),
  });

  const verifyMutation = useMutation({
    mutationFn: () => verifyGreCredentials(environment),
    onSuccess: (verification) => {
      if (verification.status === "READY") {
        setSuccessMessage(verificationMessage(verification));
        setErrorMessage(null);
        setConnectionOpen(false);
      } else {
        setSuccessMessage(null);
        setErrorMessage(verificationMessage(verification));
      }
    },
    onError: (error: Error) => {
      setSuccessMessage(null);
      setErrorMessage(error.message);
    },
  });

  const saveMutation = useMutation({
    mutationFn: () =>
      saveGreCredentials(environment, {
        client_id: clientId.trim(),
        client_secret: clientSecret,
      }),
    onSuccess: async () => {
      setClientSecret("");
      setShowSecret(false);
      setSuccessMessage(null);
      setErrorMessage(null);
      await queryClient.invalidateQueries({
        queryKey: configuracionKeys.greCredentials(environment),
      });
      verifyMutation.mutate();
    },
    onError: (error: Error) => {
      setSuccessMessage(null);
      setErrorMessage(error.message);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteGreCredentials(environment),
    onSuccess: async () => {
      setClientId("");
      setClientSecret("");
      setSuccessMessage("Credenciales GRE eliminadas para el entorno seleccionado.");
      setErrorMessage(null);
      setConnectionOpen(false);
      verifyMutation.reset();
      await queryClient.invalidateQueries({
        queryKey: configuracionKeys.greCredentials(environment),
      });
    },
    onError: (error: Error) => {
      setSuccessMessage(null);
      setErrorMessage(error.message);
    },
  });

  const metadata = metadataQuery.data;
  const configured = Boolean(metadata?.configured);
  const appUrl = typeof window === "undefined" ? "https://tudominio.com" : window.location.origin;
  const isConnecting = saveMutation.isPending || verifyMutation.isPending;

  function changeEnvironment(value: string) {
    setEnvironment(value as GreCredentialEnvironment);
    setConnectionOpen(false);
    setClientId("");
    setClientSecret("");
    setShowSecret(false);
    setErrorMessage(null);
    setSuccessMessage(null);
    setCopiedField(null);
    verifyMutation.reset();
  }

  function openConnection() {
    if (!canManage) {
      return;
    }
    setConnectionOpen(true);
    setErrorMessage(null);
    setSuccessMessage(null);
  }

  function closeConnection() {
    setConnectionOpen(false);
    setClientSecret("");
    setShowSecret(false);
    setErrorMessage(null);
    setCopiedField(null);
  }

  function handleConnect() {
    if (!canManage) {
      return;
    }
    if (!clientId.trim() || !clientSecret) {
      setErrorMessage("Completa Client ID y Client Secret.");
      return;
    }
    setSuccessMessage(null);
    setErrorMessage(null);
    saveMutation.mutate();
  }

  function handleVerify() {
    setErrorMessage(null);
    setSuccessMessage(null);
    verifyMutation.mutate();
  }

  async function copyValue(field: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedField(field);
      window.setTimeout(() => {
        setCopiedField((current) => (current === field ? null : current));
      }, 2000);
    } catch {
      setErrorMessage("No se pudo copiar al portapapeles. Copia el valor manualmente.");
    }
  }

  return (
    <div className="space-y-5">
      {metadataQuery.error ? (
        <Alert title="No se pudieron cargar las credenciales GRE">{metadataQuery.error.message}</Alert>
      ) : null}
      {!connectionOpen && errorMessage ? (
        <Alert title="Conexión con SUNAT">{errorMessage}</Alert>
      ) : null}
      {!connectionOpen && successMessage ? (
        <Alert title="Conexión con SUNAT">{successMessage}</Alert>
      ) : null}
      {!canManage ? (
        <Alert title="Solo lectura">
          Necesitas el permiso para administrar credenciales GRE para conectar, guardar o
          eliminar.
        </Alert>
      ) : null}

      <div className="rounded-2xl border border-primary/25 bg-primary/5 p-5 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-4">
            <div className="rounded-full bg-primary/10 p-3 text-primary">
              <svg
                aria-hidden="true"
                className="h-6 w-6"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
              >
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.65 17.65l1.42 1.42M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.65 6.35l1.42-1.42" />
              </svg>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Integración SUNAT
              </p>
              <h3 className="text-lg font-semibold text-foreground">Conectar con SUNAT</h3>
              <p className="max-w-xl text-sm text-muted-foreground">
                Configura tu conexión para emitir guías de remisión electrónicas directamente
                desde SYSTUTOR. Solo necesitas realizar este proceso una vez.
              </p>
            </div>
          </div>
          <span
            className={
              configured
                ? "inline-flex items-center rounded-full border border-success/30 bg-success/10 px-3 py-1 text-xs font-medium text-success"
                : "inline-flex items-center rounded-full border border-border bg-muted px-3 py-1 text-xs font-medium text-muted-foreground"
            }
          >
            {configured ? "Conectado" : "Sin conectar"}
          </span>
        </div>

        <div className="mt-5 flex flex-col gap-3 border-t border-primary/15 pt-5 sm:flex-row sm:items-end sm:justify-between">
          <label className="block w-full max-w-xs space-y-1 text-sm">
            <span className="text-foreground">Entorno de conexión</span>
            <Select
              value={environment}
              onChange={changeEnvironment}
              options={ENVIRONMENTS}
              placeholder="Selecciona entorno"
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={!canManage} onClick={openConnection}>
              Conectarse a SUNAT
            </Button>
            {configured ? (
              <Button
                type="button"
                variant="secondary"
                disabled={!canManage || verifyMutation.isPending}
                onClick={handleVerify}
              >
                {verifyMutation.isPending ? "Validando…" : "Validar conexión"}
              </Button>
            ) : null}
            {configured ? (
              <Button
                type="button"
                variant="secondary"
                disabled={!canManage || deleteMutation.isPending}
                onClick={() => deleteMutation.mutate()}
              >
                {deleteMutation.isPending ? "Eliminando…" : "Eliminar"}
              </Button>
            ) : null}
          </div>
        </div>

        {metadataQuery.isLoading ? (
          <p className="mt-4 text-sm text-muted-foreground">Cargando credenciales GRE…</p>
        ) : (
          <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs uppercase text-muted-foreground">RUC</dt>
              <dd>{metadata?.ruc ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-muted-foreground">Entorno</dt>
              <dd>{metadata?.environment ?? environment}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-muted-foreground">Actualizado</dt>
              <dd>
                {metadata?.updated_at
                  ? new Date(metadata.updated_at).toLocaleString()
                  : "—"}
              </dd>
            </div>
          </dl>
        )}
      </div>

      <Dialog
        open={connectionOpen}
        title="Conectar con SUNAT"
        onClose={closeConnection}
        maxWidthClassName="max-w-2xl"
        maxHeightClassName="max-h-[90vh]"
        actions={
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="secondary" onClick={closeConnection}>
              Cancelar
            </Button>
            <Button type="button" disabled={!canManage || isConnecting} onClick={handleConnect}>
              {isConnecting ? "Conectando…" : "Validar y conectar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-5 text-sm">
          {errorMessage ? <Alert title="Conexión con SUNAT">{errorMessage}</Alert> : null}
          {successMessage ? <Alert title="Conexión con SUNAT">{successMessage}</Alert> : null}

          <p className="text-muted-foreground">
            Solo necesitas realizar este proceso una vez. Al finalizar, SYSTUTOR gestionará
            automáticamente la conexión con SUNAT.
          </p>

          <ol className="space-y-4">
            <li className="flex gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                1
              </span>
              <span className="text-foreground">Ingresa a SUNAT con tu Clave SOL.</span>
            </li>
            <li className="flex gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                2
              </span>
              <span className="text-foreground">
                En el buscador busca <strong>API</strong> y haz click en{" "}
                <strong>Gestión Credenciales de API SUNAT</strong>.
              </span>
            </li>
            <li className="flex gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                3
              </span>
              <div className="min-w-0 flex-1 space-y-3">
                <p className="text-foreground">Registra la aplicación con los siguientes datos:</p>
                <div className="rounded-lg border border-border bg-surface">
                  <div className="flex items-center justify-between gap-3 border-b border-border p-3">
                    <div className="min-w-0">
                      <p className="text-xs uppercase text-muted-foreground">Nombre</p>
                      <p className="font-mono text-sm text-foreground">{APP_NAME}</p>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      className="px-2 py-1 text-xs"
                      onClick={() => copyValue("name", APP_NAME)}
                    >
                      {copiedField === "name" ? "Copiado" : "Copiar"}
                    </Button>
                  </div>
                  <div className="flex items-center justify-between gap-3 border-b border-border p-3">
                    <div className="min-w-0">
                      <p className="text-xs uppercase text-muted-foreground">URL</p>
                      <p className="break-all font-mono text-sm text-foreground">{appUrl}</p>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      className="shrink-0 px-2 py-1 text-xs"
                      onClick={() => copyValue("url", appUrl)}
                    >
                      {copiedField === "url" ? "Copiado" : "Copiar"}
                    </Button>
                  </div>
                  <div className="grid gap-3 p-3 sm:grid-cols-2">
                    <div>
                      <p className="text-xs uppercase text-muted-foreground">Permiso</p>
                      <p className="text-sm text-foreground">GRE Emisión de Comprobantes</p>
                    </div>
                    <div>
                      <p className="text-xs uppercase text-muted-foreground">Alcance</p>
                      <p className="text-sm text-foreground">Desktop</p>
                    </div>
                  </div>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => window.open(SUNAT_PORTAL_URL, "_blank", "noopener,noreferrer")}
                >
                  Abrir portal SUNAT →
                </Button>
              </div>
            </li>
            <li className="flex gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                4
              </span>
              <span className="text-foreground">Copia las credenciales generadas por SUNAT.</span>
            </li>
          </ol>

          <div className="space-y-4 rounded-lg border border-border bg-surface p-4">
            <label className="block space-y-1">
              <span className="text-foreground">Client ID</span>
              <Input
                value={clientId}
                onChange={(event) => setClientId(event.target.value)}
                autoComplete="off"
                disabled={!canManage}
                placeholder="Introduce tu Client ID"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-foreground">Client Secret</span>
              <div className="relative">
                <Input
                  type={showSecret ? "text" : "password"}
                  value={clientSecret}
                  onChange={(event) => setClientSecret(event.target.value)}
                  autoComplete="new-password"
                  disabled={!canManage}
                  className="pr-20"
                  placeholder="Introduce tu Client Secret"
                />
                <button
                  type="button"
                  onClick={() => setShowSecret((visible) => !visible)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
                >
                  {showSecret ? "Ocultar" : "Ver"}
                </button>
              </div>
            </label>
          </div>

          <p className="text-xs text-muted-foreground">
            Tus credenciales se almacenarán de forma cifrada. SYSTUTOR gestionará
            automáticamente la conexión con SUNAT.
          </p>
        </div>
      </Dialog>
    </div>
  );
}
