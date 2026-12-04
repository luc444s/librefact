import type { PluginFrontendContext, PluginFrontendRegistration } from "@systutor/sdk/frontend";

import { ModalDetalleCliente } from "./components/ModalDetalleCliente";
import { ModalNuevoCliente } from "./components/ModalNuevoCliente";

export { CustomerSearchDialog } from "./components/CustomerSearchDialog";
export { ModalNuevoCliente, ModalDetalleCliente };

export function registerPlugin(_ctx: PluginFrontendContext): PluginFrontendRegistration {
  return {
    pluginId: "crm",
    routes: [],
    navigation: [],
    widgets: [],
  };
}
