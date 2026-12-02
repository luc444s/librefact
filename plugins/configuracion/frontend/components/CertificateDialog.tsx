import { useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { FileUpload } from "@systutor/shell/ui/file-upload";
import { Input } from "@systutor/shell/ui/input";

import { configuracionKeys, deleteCertificate, getCertificate, importCertificate } from "../api";
import type { CertificateMetadata } from "../types";

const MAX_FILE_BYTES = 5 * 1024 * 1024;

type CertificateDialogProps = {
  open: boolean;
  onClose: () => void;
};

export function CertificateDialog({ open, onClose }: CertificateDialogProps) {
  return (
    <Dialog
      open={open}
      title="Certificado SUNAT"
      description="Carga el certificado .p12 y las credenciales SOL que el adaptador usará para firmar."
      onClose={onClose}
      maxWidthClassName="max-w-3xl"
    >
      <CertificateSettings onClose={onClose} />
    </Dialog>
  );
}

export function CertificateSettings({ onClose }: { onClose?: () => void }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState("");
  const [ruc, setRuc] = useState("");
  const [solUser, setSolUser] = useState("");
  const [solPassword, setSolPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const certificateQuery = useQuery({
    queryKey: configuracionKeys.certificate,
    queryFn: getCertificate,
  });

  const importMutation = useMutation({
    mutationFn: importCertificate,
    onSuccess: (metadata: CertificateMetadata) => {
      queryClient.invalidateQueries({ queryKey: configuracionKeys.certificate });
      setErrorMessage(null);
      setSuccessMessage(`Certificado ${metadata.fingerprint_sha256.slice(0, 12)}… activo para RUC ${metadata.ruc}.`);
      setFile(null);
      setPassword("");
      setSolPassword("");
    },
    onError: (error: Error) => {
      setSuccessMessage(null);
      setErrorMessage(error.message);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteCertificate,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: configuracionKeys.certificate });
      setSuccessMessage("Certificado eliminado.");
      setErrorMessage(null);
    },
    onError: (error: Error) => setErrorMessage(error.message),
  });

  function handleFiles(files: File[]) {
    const candidate = files[0] ?? null;
    if (!candidate) {
      return;
    }
    if (!/\.(p12|pfx)$/i.test(candidate.name)) {
      setFile(null);
      setErrorMessage("Solo se aceptan archivos .p12 o .pfx.");
      return;
    }
    if (candidate.size > MAX_FILE_BYTES) {
      setFile(null);
      setErrorMessage("El archivo supera los 5 MB.");
      return;
    }
    setErrorMessage(null);
    setFile(candidate);
  }

  function handleSubmit() {
    if (!file) {
      setErrorMessage("Selecciona un archivo .p12 o .pfx.");
      return;
    }
    if (!/^\d{11}$/.test(ruc)) {
      setErrorMessage("El RUC debe tener 11 dígitos.");
      return;
    }
    if (!password || !solUser || !solPassword) {
      setErrorMessage("Completa la contraseña del certificado y las credenciales SOL.");
      return;
    }
    setSuccessMessage(null);
    importMutation.mutate({
      file,
      password,
      ruc,
      sol_user: solUser,
      sol_password: solPassword,
    });
  }

  const current = certificateQuery.data;

  return (
      <div className="space-y-5">
        {certificateQuery.error ? <Alert title="No se pudo cargar el certificado">{certificateQuery.error.message}</Alert> : null}
        {errorMessage ? <Alert title="No se pudo guardar el certificado">{errorMessage}</Alert> : null}
        {successMessage ? <Alert title="Certificado actualizado">{successMessage}</Alert> : null}

        {certificateQuery.isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando certificado…</p>
        ) : current ? (
          <div className="rounded-md border border-border p-4 text-sm">
            <p className="font-medium text-foreground">Certificado activo · RUC {current.ruc}</p>
            <p className="text-muted-foreground">{current.subject}</p>
            <dl className="mt-3 grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-xs uppercase text-muted-foreground">Huella SHA-256</dt>
                <dd className="break-all font-mono text-xs">{current.fingerprint_sha256}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase text-muted-foreground">Vigencia</dt>
                <dd>{new Date(current.not_before).toLocaleDateString()} – {new Date(current.not_after).toLocaleDateString()}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase text-muted-foreground">Usuario SOL</dt>
                <dd>{current.sol_user}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase text-muted-foreground">Archivo</dt>
                <dd>{current.filename}</dd>
              </div>
            </dl>
            <p className="mt-4 text-xs text-muted-foreground">
              Para reemplazar el certificado, elimínalo primero.
            </p>
            <Button
              type="button"
              variant="secondary"
              className="mt-4"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate()}
            >
              Eliminar certificado
            </Button>
          </div>
        ) : (
          <div className="space-y-5">
            <FileUpload
              accept=".p12,.pfx"
              onFiles={handleFiles}
            />
            {file ? <p className="text-sm text-foreground">Archivo seleccionado: {file.name}</p> : null}

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="space-y-1 text-sm">
                <span className="text-foreground">Contraseña del certificado</span>
                <Input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="new-password"
                />
              </label>
              <label className="space-y-1 text-sm">
                <span className="text-foreground">RUC emisor (11 dígitos)</span>
                <Input
                  value={ruc}
                  onChange={(event) => setRuc(event.target.value)}
                  inputMode="numeric"
                  maxLength={11}
                />
              </label>
              <label className="space-y-1 text-sm">
                <span className="text-foreground">Usuario SOL</span>
                <Input
                  value={solUser}
                  onChange={(event) => setSolUser(event.target.value)}
                  autoComplete="off"
                />
              </label>
              <label className="space-y-1 text-sm">
                <span className="text-foreground">Clave SOL</span>
                <Input
                  type="password"
                  value={solPassword}
                  onChange={(event) => setSolPassword(event.target.value)}
                  autoComplete="new-password"
                />
              </label>
            </div>

            <div className="flex justify-end gap-2">
              {onClose ? <Button type="button" variant="secondary" onClick={onClose}>Cerrar</Button> : null}
              <Button type="button" disabled={importMutation.isPending} onClick={handleSubmit}>
                {importMutation.isPending ? "Cargando…" : "Guardar certificado"}
              </Button>
            </div>
          </div>
        )}
      </div>
  );
}
