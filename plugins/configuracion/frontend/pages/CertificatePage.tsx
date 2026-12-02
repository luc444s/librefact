import { useState } from "react";

import { useNavigate } from "../../../../apps/web/src/lib/router";

import { CertificateDialog } from "../components/CertificateDialog";

export function CertificatePage() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(true);

  function handleClose() {
    setOpen(false);
    navigate(-1);
  }

  return (
    <div className="space-y-6 p-6">
      <div>
        <p className="text-sm font-medium uppercase tracking-wide text-muted-foreground">Configuración / Facturación</p>
        <h1 className="text-2xl font-semibold text-foreground">Certificado SUNAT</h1>
        <p className="text-sm text-muted-foreground">
          El certificado y las credenciales SOL se usan para firmar los comprobantes emitidos por el adaptador.
        </p>
      </div>
      <CertificateDialog open={open} onClose={handleClose} />
    </div>
  );
}
