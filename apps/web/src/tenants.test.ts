import { describe, expect, it } from "vitest";
import {
  filterPermissionsByModule, filterTenants, permissionModules,
  toggleSelection,
} from "./features/tenants/TenantsPage";
import type { CoreTenant } from "./features/core-management/api";

const tenant: CoreTenant = {
  id: "1", name: "Acme Corp", slug: "acme", domain: "acme.test", site_suffix: null,
  active: true, user_count: 2, role_count: 1, created_at: "", updated_at: "",
};

describe("tenant presentation helpers", () => {
  it("filters without case sensitivity", () => {
    expect(filterTenants([tenant], "CORP")).toEqual([tenant]);
    expect(filterTenants([tenant], "other")).toEqual([]);
  });
  it("toggles sorted checkbox selections", () => {
    expect(toggleSelection(["z"], "a")).toEqual(["a", "z"]);
    expect(toggleSelection(["a", "z"], "a")).toEqual(["z"]);
  });
  it("builds and applies the permission module filter", () => {
    const permissions = [{ name: "ventas.read" }, { name: "core.auth.me" }, { name: "ventas.write" }];
    expect(permissionModules(permissions.map((item) => item.name))).toEqual(["core", "ventas"]);
    expect(filterPermissionsByModule(permissions, "ventas")).toEqual([
      { name: "ventas.read" }, { name: "ventas.write" },
    ]);
  });
});
