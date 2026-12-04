import type { PluginNavigationItem } from "@systutor/sdk/frontend";

import { readStoredUiMode } from "./ui-mode-store";
import type { UiMode } from "./ui-mode-store";

export type ShellNavLinkItem = {
  kind: "link";
  label: string;
  to: string;
};

export type ShellNavActionItem = {
  kind: "action";
  label: string;
  action: "logout";
};

export type ShellNavGroupItem = {
  kind: "group";
  label: string;
  to: string;
  items: ShellNavLinkItem[];
};

export type ShellNavSection = {
  title: string;
  items: Array<ShellNavLinkItem | ShellNavActionItem | ShellNavGroupItem>;
};

type BuildShellSidebarSectionsInput = {
  permissions: string[];
  pluginNavigation: PluginNavigationItem[];
};

export function buildShellSidebarSections({
  permissions,
  pluginNavigation,
}: BuildShellSidebarSectionsInput): ShellNavSection[] {
  const systemItems: ShellNavSection["items"] = [];
  if (permissions.includes("core.platform.admin")) {
    systemItems.push({ kind: "link", label: "Dashboard", to: "/app/dashboard" });
  }

  if (permissions.includes("core.plugin.manage")) {
    systemItems.push({ kind: "link", label: "Plugins", to: "/app/plugins" });
  }
  const sections: ShellNavSection[] = systemItems.length > 0
    ? [{ title: "Sistema", items: systemItems }]
    : [];
  if (permissions.includes("core.platform.admin")) {
    sections[0].items.push({ kind: "link", label: "Tenants", to: "/app/tenants" });
  }

  const settingsItems: Array<ShellNavLinkItem | ShellNavActionItem> = [];
  if (permissions.includes("core.users.read")) {
    settingsItems.push({ kind: "link", label: "Usuarios", to: "/app/settings/users" });
  }
  if (permissions.includes("core.roles.read") || permissions.includes("core.roles.manage")) {
    settingsItems.push({ kind: "link", label: "Roles", to: "/app/settings/roles" });
  }
  if (
    permissions.includes("core.branches.read") ||
    permissions.includes("core.branches.manage")
  ) {
    settingsItems.push({ kind: "link", label: "Sucursales", to: "/app/settings/branches" });
  }
  if (settingsItems.length > 0) {
    sections.push({ title: "Ajustes", items: settingsItems });
  }

  if (pluginNavigation.length > 0) {
    const grouped = new Map<string, { parent?: PluginNavigationItem; children: PluginNavigationItem[] }>();

    for (const entry of pluginNavigation) {
      if (entry.group) {
        const g = grouped.get(entry.group) ?? { children: [] };
        g.children.push(entry);
        grouped.set(entry.group, g);
      } else {
        const g = grouped.get(entry.label) ?? { children: [] };
        g.parent = entry;
        grouped.set(entry.label, g);
      }
    }

    for (const [, group] of grouped) {
      if (group.parent && group.children.length > 0) {
        sections.push({
          title: group.parent.label,
          items: [
            { kind: "link", label: group.parent.label, to: group.parent.to },
            {
              kind: "group",
              label: group.parent.label,
              to: group.parent.to,
              items: group.children.map((child) => ({
                kind: "link" as const,
                label: child.label,
                to: child.to,
              })),
            },
          ],
        });
      } else if (group.children.length > 0) {
        sections.push({
          title: group.children[0].group!,
          items: [{
            kind: "group",
            label: group.children[0].group!,
            to: "",
            items: group.children.map((child) => ({
              kind: "link" as const,
              label: child.label,
              to: child.to,
            })),
          }],
        });
      } else if (group.parent) {
        sections.push({
          title: group.parent.label,
          items: [{ kind: "link", label: group.parent.label, to: group.parent.to }],
        });
      }
    }
  }

  const salesIndex = sections.findIndex((section) => section.title === "Ventas");
  if (salesIndex >= 0) {
    const [sales] = sections.splice(salesIndex, 1);
    sales.items = sales.items.map((item) => {
      if (item.kind !== "group") return item;
      return {
        ...item,
        items: [...item.items].sort((left, right) => {
          if (left.label === "Ventas") return -1;
          if (right.label === "Ventas") return 1;
          if (left.label === "Guías de Remisión") return -1;
          if (right.label === "Guías de Remisión") return 1;
          return left.label.localeCompare(right.label);
        }),
      };
    });
    sections.unshift(sales);
  }

  sections.push({
    title: "Sesión",
    items: [{ kind: "action", label: "Cerrar sesión", action: "logout" }],
  });

  const logisticsIndex = sections.findIndex((s) => s.title === "LOGISTICS");
  if (logisticsIndex > 0) {
    const [logistics] = sections.splice(logisticsIndex, 1);
    sections.unshift(logistics);
  }

  return sections;
}

const DYNAMIC_HIDDEN_SUFFIXES = ["/ventas/pedidos", "/ventas/emisiones"];

/** Página de aterrizaje cuando la ruta actual no existe en el menú del modo nuevo. */
export const MODE_FALLBACK_PATH: Record<UiMode, string> = {
  dynamic: "/app/ventas/centro",
  classic: "/app/ventas/pedidos",
};

/** Landing inicial de la app según el modo guardado (login, redirect raíz). */
export function uiLandingPath(): string {
  return MODE_FALLBACK_PATH[readStoredUiMode()];
}

export function isRouteHiddenInMode(to: string, mode: UiMode): boolean {
  if (mode === "dynamic") {
    return (
      DYNAMIC_HIDDEN_SUFFIXES.some((suffix) => to.endsWith(suffix)) ||
      to === "/app/gre" ||
      to.endsWith("/app/gre")
    );
  }

  return to.endsWith("/ventas/centro");
}

export function filterShellNavSectionsForMode(
  sections: ShellNavSection[],
  mode: UiMode,
): ShellNavSection[] {
  return sections
    .map((section) => {
      const items = section.items
        .map((item) => {
          if (item.kind === "link") {
            return isRouteHiddenInMode(item.to, mode) ? null : item;
          }
          if (item.kind === "group") {
            const children = item.items.filter((child) => !isRouteHiddenInMode(child.to, mode));
            if (children.length === 0) {
              return null;
            }
            return { ...item, items: children };
          }
          return item;
        })
        .filter((item): item is ShellNavSection["items"][number] => item !== null);

      return { ...section, items };
    })
    .filter((section) => section.items.length > 0);
}
