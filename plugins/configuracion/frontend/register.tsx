import type { PluginFrontendContext, PluginFrontendRegistration } from "@systutor/sdk/frontend";

import { ConfigurationPage } from "./pages/ConfigurationPage";

export function registerPlugin(ctx: PluginFrontendContext): PluginFrontendRegistration {
  return {
    pluginId: "configuracion",
    routes: [
      {
        path: "configuracion/facturacion",
        title: "Configuración",
        component: ConfigurationPage,
        requiredPermissions: ["configuracion.document_series.read", "configuracion.certificate.read"],
      },
    ],
    navigation: [
      {
        to: `${ctx.appBasePath}/configuracion/facturacion`,
        label: "Configuración",
        group: "Configuración",
        requiredPermissions: ["configuracion.document_series.read", "configuracion.certificate.read"],
      },
    ],
    widgets: [],
  };
}
