import type { PluginNavigationItem } from "@systutor/sdk/frontend";

export type VentasRouteDescriptor = {
  path: string;
  title: string;
  requiredPermissions: string[];
};

export type VentasRegistrationData = {
  routes: VentasRouteDescriptor[];
  navigation: PluginNavigationItem[];
};

const READ_PERMISSIONS = ["ventas.order.read"];

/**
 * Pure route/navigation contract for the ventas plugin. Keeping it separate
 * from the component bindings lets tests assert the mapping without importing
 * the React pages.
 */
export function buildVentasRegistrationData(appBasePath: string): VentasRegistrationData {
  return {
    routes: [
      {
        path: "ventas/centro",
        title: "Centro de ventas",
        requiredPermissions: READ_PERMISSIONS,
      },
      {
        path: "ventas/pedidos",
        title: "Órdenes de venta",
        requiredPermissions: READ_PERMISSIONS,
      },
      {
        path: "ventas/emisiones",
        title: "Emisiones SUNAT",
        requiredPermissions: READ_PERMISSIONS,
      },
    ],
    navigation: [
      {
        to: `${appBasePath}/ventas/centro`,
        label: "Centro de ventas",
        requiredPermissions: READ_PERMISSIONS,
        group: "Ventas",
      },
      {
        to: `${appBasePath}/ventas/pedidos`,
        label: "Ventas",
        requiredPermissions: READ_PERMISSIONS,
        group: "Ventas",
      },
      {
        to: `${appBasePath}/ventas/emisiones`,
        label: "Emisiones SUNAT",
        requiredPermissions: READ_PERMISSIONS,
        group: "Ventas",
      },
    ],
  };
}
