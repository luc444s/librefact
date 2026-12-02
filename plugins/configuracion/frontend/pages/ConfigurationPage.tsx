import { useState } from "react";

import { useNavigate } from "../../../../apps/web/src/lib/router";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Tabs } from "@systutor/shell/ui/tabs";

import { CertificateSettings } from "../components/CertificateDialog";
import { DocumentSeriesPage } from "./DocumentSeriesPage";

export function ConfigurationPage() {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState("series");

  return (
    <Dialog
      open
      title="Configuración"
      description="Administra la numeración fiscal y el certificado SUNAT."
      onClose={() => navigate(-1)}
      maxWidthClassName="max-w-5xl"
      maxHeightClassName="max-h-[90vh]"
    >
      <Tabs
        value={activeTab}
        onChange={setActiveTab}
        tabs={[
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
        ]}
      />
    </Dialog>
  );
}
