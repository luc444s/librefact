import { useState } from "react";

import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { useNavigate } from "../../../../apps/web/src/lib/router";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Tabs } from "@systutor/shell/ui/tabs";

import { CertificateSettings } from "../components/CertificateDialog";
import { GreCredentialSettings } from "../components/GreCredentialSettings";
import { NubefactCompatibleSettings } from "../components/NubefactCompatibleSettings";
import { FiscalEnvironmentSettings } from "../components/FiscalEnvironmentSettings";
import { R2ArchiveSettings } from "../components/R2ArchiveSettings";
import { DocumentSeriesPage } from "./DocumentSeriesPage";

export function ConfigurationPage() {
  const navigate = useNavigate();
  const permissions = useAuthStore((state) => state.permissions ?? []);
  const [activeTab, setActiveTab] = useState("series");
  const tabs = [
    {
      value: "fiscal-environment",
      label: "Entorno fiscal",
      content: <FiscalEnvironmentSettings />,
    },
    {
      value: "series",
      label: "Series y correlativos",
      content: <DocumentSeriesPage embedded />,
    },
    {
      value: "certificates",
      label: "Certificados",
      content: <CertificateSettings />,
    },
  ];
  if (permissions.includes("configuracion.gre_credentials.read")) {
    tabs.push({
      value: "gre-credentials",
      label: "Credenciales GRE",
      content: <GreCredentialSettings />,
    });
  }
  if (permissions.includes("nubefact_compat.credentials.manage")) {
    tabs.push({
      value: "nubefact-compatible",
      label: "API Nubefact-compatible",
      content: <NubefactCompatibleSettings />,
    });
  }
  if (permissions.includes("configuracion.r2_archive.read")) {
    tabs.push({
      value: "r2-archive",
      label: "Archivo R2",
      content: <R2ArchiveSettings />,
    });
  }

  return (
    <Dialog
      open
      title="Configuración"
      description="Administra la numeración fiscal y el certificado SUNAT."
      onClose={() => navigate(-1)}
      maxWidthClassName="max-w-5xl"
      maxHeightClassName="max-h-[90vh]"
    >
      <Tabs value={activeTab} onChange={setActiveTab} tabs={tabs} />
    </Dialog>
  );
}
