import type {
  PluginFrontendContext,
  PluginFrontendRegistration,
} from "@systutor/sdk/frontend";

export function registerPlugin(
  _context: PluginFrontendContext,
): PluginFrontendRegistration {
  return {
    pluginId: "fiscal_annulments",
    routes: [],
    navigation: [],
    widgets: [],
  };
}
