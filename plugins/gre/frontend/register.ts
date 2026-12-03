import type { PluginFrontendContext, PluginFrontendRegistration } from "@systutor/sdk/frontend";

import { GreDetailPage } from "./pages/GreDetailPage";
import { GreListPage } from "./pages/GreListPage";
import { GreNewPage } from "./pages/GreNewPage";

export const GRE_READ_PERMISSIONS = ["gre.despatch.read"];
export const GRE_MANAGE_PERMISSIONS = ["gre.despatch.manage"];

export function registerPlugin(ctx: PluginFrontendContext): PluginFrontendRegistration {
  const base = `${ctx.appBasePath}/gre`;
  return {
    pluginId: "gre",
    routes: [
      {
        path: "gre",
        title: "Guías de Remisión",
        component: GreListPage,
        requiredPermissions: GRE_READ_PERMISSIONS,
      },
      {
        path: "gre/nueva",
        title: "Nueva GRE",
        component: GreNewPage,
        requiredPermissions: GRE_MANAGE_PERMISSIONS,
      },
      {
        path: "gre/:id",
        title: "Detalle GRE",
        component: GreDetailPage,
        requiredPermissions: GRE_READ_PERMISSIONS,
      },
    ],
    navigation: [
      {
        to: base,
        label: "Guías de Remisión",
        group: "Ventas",
        requiredPermissions: GRE_READ_PERMISSIONS,
      },
    ],
    widgets: [],
  };
}
