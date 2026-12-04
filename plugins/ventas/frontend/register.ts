import type { PluginFrontendContext, PluginFrontendRegistration } from "@systutor/sdk/frontend";

import { SalesOrdersPage } from "./pages/SalesOrdersPage";
import { EmisionesPage } from "../facturacion/frontend/pages/EmisionesPage";
import { CentroVentasPage } from "./center/CentroVentasPage";
import { buildVentasRegistrationData } from "./registration";

const ROUTE_COMPONENTS: Record<string, PluginFrontendRegistration["routes"][number]["component"]> = {
  "ventas/centro": CentroVentasPage,
  "ventas/pedidos": SalesOrdersPage,
  "ventas/emisiones": EmisionesPage,
};

export function registerPlugin(ctx: PluginFrontendContext): PluginFrontendRegistration {
  const { routes, navigation } = buildVentasRegistrationData(ctx.appBasePath);

  return {
    pluginId: "ventas",
    routes: routes.map((route) => ({
      ...route,
      component: ROUTE_COMPONENTS[route.path],
    })),
    navigation,
    widgets: [],
  };
}
