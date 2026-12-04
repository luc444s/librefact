import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useMemo, useState } from "react";
import { Alert } from "@systutor/shell/ui/alert";
import { Badge } from "@systutor/shell/ui/badge";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { Input } from "@systutor/shell/ui/input";
import {
  CoreTenant, coreManagementKeys, createCoreTenant, createTenantUser, listCorePermissions, listCoreTenants, listTenantRoles,
  listTenantUsers, setCoreTenantActive, updateTenantRolePermissions,
} from "../core-management/api";

export function filterTenants(items: CoreTenant[], search: string) {
  const term = search.trim().toLowerCase();
  if (!term) return items;
  return items.filter((item) => [item.name, item.slug, item.domain ?? ""].some((v) => v.toLowerCase().includes(term)));
}

export function toggleSelection(items: string[], value: string) {
  return items.includes(value) ? items.filter((item) => item !== value) : [...items, value].sort();
}

export function permissionModules(names: string[]) {
  return Array.from(new Set(names.map((name) => name.split(".")[0]))).sort();
}

export function filterPermissionsByModule<T extends { name: string }>(items: T[], module: string) {
  return module === "all" ? items : items.filter((item) => item.name.startsWith(`${module}.`));
}

export function TenantsPage() {
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [selected, setSelected] = useState<CoreTenant | null>(null);
  const [tab, setTab] = useState<"users" | "roles">("users");
  const [managementError, setManagementError] = useState<string | null>(null);
  const [selectedRoleId, setSelectedRoleId] = useState("");
  const [selectedPermissions, setSelectedPermissions] = useState<string[]>([]);
  const [permissionModule, setPermissionModule] = useState("all");
  const tenants = useQuery({ queryKey: [...coreManagementKeys.tenants], queryFn: () => listCoreTenants() });
  const users = useQuery({
    queryKey: [...coreManagementKeys.tenants, selected?.id, "users"],
    queryFn: () => listTenantUsers(selected!.id), enabled: Boolean(selected),
  });
  const roles = useQuery({
    queryKey: [...coreManagementKeys.tenants, selected?.id, "roles"],
    queryFn: () => listTenantRoles(selected!.id), enabled: Boolean(selected),
  });
  const permissions = useQuery({
    queryKey: [...coreManagementKeys.permissions], queryFn: listCorePermissions,
    enabled: Boolean(selected) && tab === "roles",
  });
  const refresh = () => client.invalidateQueries({ queryKey: [...coreManagementKeys.tenants] });
  const toggle = useMutation({
    mutationFn: (tenant: CoreTenant) => setCoreTenantActive(tenant.id, !tenant.active), onSuccess: refresh,
  });
  const visible = useMemo(() => filterTenants(tenants.data ?? [], search), [tenants.data, search]);

  async function refreshTenantDetails() {
    if (!selected) return;
    await Promise.all([
      client.invalidateQueries({ queryKey: [...coreManagementKeys.tenants, selected.id, "users"] }),
      client.invalidateQueries({ queryKey: [...coreManagementKeys.tenants, selected.id, "roles"] }),
      refresh(),
    ]);
  }

  async function submitUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setManagementError(null);
    const data = new FormData(event.currentTarget);
    try {
      await createTenantUser(selected!.id, {
        name: String(data.get("name")).trim() || String(data.get("email")),
        email: String(data.get("email")), password: String(data.get("password")),
        branch_id: null, role_ids: [],
      });
      event.currentTarget.reset(); await refreshTenantDetails();
    } catch (reason) { setManagementError(reason instanceof Error ? reason.message : "No se pudo crear el usuario"); }
  }

  async function submitTenant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    const form = event.currentTarget;
    const data = new FormData(form);
    const fullName = String(data.get("initial_name") ?? "").trim();
    try {
      await createCoreTenant({
        name: String(data.get("tenant_name") ?? "").trim(),
        slug: String(data.get("slug") ?? "").trim(),
        domain: String(data.get("domain") ?? "").trim() || null,
        site_suffix: String(data.get("site_suffix") ?? "").trim() || null,
        initial_user: {
          name: fullName || String(data.get("initial_email") ?? "").trim(),
          email: String(data.get("initial_email") ?? "").trim(),
          password: String(data.get("initial_password") ?? ""),
        },
      });
      form.reset();
      await refresh();
      setCreating(false);
    } catch (reason) {
      setCreateError(reason instanceof Error ? reason.message : "No se pudo crear el tenant");
    }
  }

  async function saveRolePermissions() {
    setManagementError(null);
    try {
      await updateTenantRolePermissions(selected!.id, selectedRoleId, selectedPermissions);
      await refreshTenantDetails();
    } catch (reason) { setManagementError(reason instanceof Error ? reason.message : "No se pudieron guardar los permisos"); }
  }

  const primaryClass = "bg-primary text-primary-foreground hover:bg-primary/90";
  return <section className="space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h1 className="text-xl font-semibold">Tenants</h1><p className="text-sm text-muted-foreground">Administra organizaciones, usuarios y permisos desde un solo lugar.</p></div>
      <Button className={primaryClass} onClick={() => { setCreateError(null); setCreating(true); }}>Crear tenant</Button>
    </div>
    <div className="flex items-center gap-3"><Input className="max-w-xl" aria-label="Buscar tenants" placeholder="Buscar por nombre, dominio o slug…" value={search} onChange={(e) => setSearch(e.target.value)} /><span className="whitespace-nowrap text-xs font-semibold uppercase tracking-wider text-muted-foreground">{visible.length} tenant{visible.length === 1 ? "" : "s"}</span></div>
    {tenants.error ? <Alert title="No se pudieron cargar los tenants">Revisa permisos o conectividad.</Alert> : null}
    <div className="overflow-x-auto rounded-md border border-border bg-card"><table className="w-full min-w-[850px] text-sm"><thead className="border-b border-border bg-muted/40 text-left text-[10px] uppercase tracking-widest text-muted-foreground"><tr><th className="p-3">Nombre</th><th className="p-3">Slug</th><th className="p-3">Dominio</th><th className="p-3">Sufijo del sitio</th><th className="p-3">Estado</th><th className="p-3">Acciones</th></tr></thead><tbody className="divide-y divide-border">{visible.map((tenant) =>
      <tr key={tenant.id} className="hover:bg-muted/20"><td className="p-3 font-semibold">{tenant.name}</td><td className="p-3 font-mono text-xs">{tenant.slug}</td><td className="p-3">{tenant.domain ?? "—"}</td><td className="p-3 font-mono text-xs">{tenant.site_suffix ?? "—"}</td><td className="p-3"><Badge className={tenant.active ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}>{tenant.active ? "Activo" : "Inactivo"}</Badge></td><td className="p-3"><Button variant="secondary" onClick={() => { setSelected(tenant); setManagementError(null); }}>Usuarios</Button></td></tr>)}</tbody></table>{visible.length === 0 ? <p className="p-8 text-center text-muted-foreground">No se encontraron tenants.</p> : null}</div>
    {creating ? <div className="fixed inset-0 z-50 grid place-items-center bg-background/80 p-3" onMouseDown={(event) => { if (event.target === event.currentTarget) setCreating(false); }}><Card className="max-h-[92vh] w-full max-w-5xl overflow-y-auto shadow-2xl"><CardHeader><CardTitle>Crear tenant</CardTitle><p className="text-sm text-muted-foreground">Registra la organización y su usuario base.</p></CardHeader><CardContent><form className="space-y-4" onSubmit={submitTenant}>
      <div className="flex flex-wrap gap-3"><label className="min-w-48 flex-1 text-xs text-muted-foreground">Name<Input className="mt-1" name="tenant_name" required /></label><label className="min-w-48 flex-1 text-xs text-muted-foreground">Slug<Input className="mt-1" name="slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" /></label></div>
      <div className="space-y-2"><h3 className="font-medium">Tenant base user</h3><div className="flex flex-wrap gap-3"><label className="min-w-48 flex-1 text-xs text-muted-foreground">Email<Input className="mt-1" name="initial_email" type="email" required /></label><label className="min-w-48 flex-1 text-xs text-muted-foreground">Password<Input className="mt-1" name="initial_password" type="password" minLength={8} required /></label><label className="min-w-48 flex-1 text-xs text-muted-foreground">Full name (optional)<Input className="mt-1" name="initial_name" /></label></div></div>
      {createError ? <Alert title="No se pudo crear el tenant">{createError}</Alert> : null}<div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setCreating(false)}>Cancelar</Button><Button className={primaryClass} type="submit">Crear tenant</Button></div>
    </form></CardContent></Card></div> : null}
    {selected ? <div className="fixed inset-0 z-50 grid place-items-center bg-background/80 p-3" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelected(null); }}><Card className="max-h-[92vh] w-full max-w-5xl overflow-y-auto shadow-2xl"><CardHeader className="flex-row items-start justify-between"><div><CardTitle>Usuarios de {selected.name}</CardTitle><p className="text-sm text-muted-foreground">Gestiona accesos y roles de este tenant.</p></div><Button variant="secondary" onClick={() => setSelected(null)}>Cerrar</Button></CardHeader><CardContent className="space-y-4">
      <div className="flex border-b border-border">{(["users", "roles"] as const).map((item) => <button key={item} className={`border-b-2 px-4 py-2 text-sm font-medium ${tab === item ? "border-primary text-foreground" : "border-transparent text-muted-foreground"}`} onClick={() => setTab(item)}>{item === "users" ? "Usuarios" : "Roles"}</button>)}</div>
      {managementError ? <Alert title="No se pudo completar la operación">{managementError}</Alert> : null}
      {tab === "users" ? <div className="space-y-4">
        <form className="space-y-3" onSubmit={submitUser}><h3 className="font-medium">Tenant base user</h3>
          <div className="flex flex-wrap gap-3"><label className="min-w-48 flex-1 text-xs text-muted-foreground">Email<Input className="mt-1" name="email" type="email" required /></label><label className="min-w-48 flex-1 text-xs text-muted-foreground">Password<Input className="mt-1" name="password" type="password" minLength={8} required /></label><label className="min-w-48 flex-1 text-xs text-muted-foreground">Full name (optional)<Input className="mt-1" name="name" /></label></div>
          <Button className={primaryClass} type="submit">Guardar usuario</Button>
        </form><div className="divide-y divide-border rounded border border-border">{(users.data ?? []).map((user) => <div className="flex justify-between gap-3 p-2 text-sm" key={user.id}><span>{user.email}</span><span className="text-muted-foreground">{user.name}</span></div>)}</div>
      </div> : null}
      {tab === "roles" ? <div className="space-y-3"><h3 className="font-medium">Editar permisos del rol</h3>
        <select className="w-full rounded-md border bg-background p-2" value={selectedRoleId} onChange={(event) => {
          const role = (roles.data ?? []).find((item) => item.id === event.target.value);
          setSelectedRoleId(event.target.value); setSelectedPermissions(role ? [...role.permissions].sort() : []);
        }}><option value="">Seleccionar rol</option>{(roles.data ?? []).map((role) => <option key={role.id} value={role.id}>{role.name}</option>)}</select>
        <select className="w-full rounded-md border bg-background p-2" value={permissionModule} onChange={(event) => setPermissionModule(event.target.value)}><option value="all">Todos los módulos</option>{permissionModules((permissions.data ?? []).map((item) => item.name)).map((module) => <option key={module} value={module}>{module}</option>)}</select>
        <div className="max-h-72 overflow-y-auto rounded border border-border p-2"><div className="grid gap-x-4 gap-y-1 md:grid-cols-2">{filterPermissionsByModule(permissions.data ?? [], permissionModule).map((permission) => <label className="flex items-center gap-2 py-1 font-mono text-xs" key={permission.id}><input type="checkbox" checked={selectedPermissions.includes(permission.name)} onChange={() => setSelectedPermissions(toggleSelection(selectedPermissions, permission.name))} />{permission.name}</label>)}</div></div>
        <Button className={primaryClass} disabled={!selectedRoleId} onClick={saveRolePermissions}>Guardar permisos</Button>
      </div> : null}
    </CardContent></Card></div> : null}
  </section>;
}
