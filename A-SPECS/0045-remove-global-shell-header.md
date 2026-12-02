# A.SPEC 0045 — Remove global shell header

> `risk: low` — pure presentation change, reversible, no backend/auth/persistence changes.
> Execution mode: `mechanical` (trivial reversible presentation change, ≤3 files — ADD README §modos).

## WHY

The desktop shell renders a global header at the top of every non-POS page containing:

- `Tenant: …` / `Branch: …` / `User: …` (from `ShellHeader`)
- the current user full name and email
- a `Cerrar sesión` button

The user asked to delete this block. It is redundant: the sidebar already exposes the same `Cerrar sesión` action (`apps/web/src/features/shell/navigation.ts`) and the tenant/branch/user context is available elsewhere. On mobile it was already hidden by A.SPEC 0025, so the change only affects desktop.

## WHAT

The global header block is no longer rendered in `AppLayout` on desktop. No `<header>` element with Tenant/Branch/User, user name/email, or logout button appears in the app shell.

## SCOPE

- `apps/web/src/shared/layout/AppLayout.tsx` — remove the `<header>` block and the now-unused imports/locals that only fed it.
- `apps/web/src/shared/layout/ShellHeader.tsx` — delete the component (becomes unused; sole consumer was `AppLayout`).

## OUT OF SCOPE

- Backend auth, tenant/branch/user stores, or seed data.
- Sidebar navigation and its `Cerrar sesión` action.
- POS immersive layout or mobile drawer behavior (A.SPEC 0025).
- Router, login redirect, theme toggle, permissions/roles, plugin routes.

## CONTRACT

### Preconditions

- Authenticated desktop session; `AppLayout` renders the non-POS branch.

### Postconditions

- `AppLayout` renders no `<header>` element.
- The strings `Tenant:`, `Branch:`, `User:`, `Cerrar sesión`, and the user email block are absent from `AppLayout.tsx`.
- `ShellHeader.tsx` no longer exists.
- `npm run typecheck` PASS; `npm --prefix apps/web run build` PASS.

## INVARIANTS

```yaml
invariants:
  - "Desktop fixed sidebar remains visible (lg:block w-60 Sidebar)."
  - "Logout remains reachable on desktop via the sidebar Cerrar sesión action."
  - "Mobile/POS layout, hamburger drawer and swipe behavior are unchanged."
  - "Auth store, bootstrap, token handling and login redirect are unchanged."
  - "ThemeToggle remains rendered in the sidebar footer."
```

## VERIFICATION

Ejecutadas y resultados observados (2026-12-01):

- `npm run typecheck` → PASS (exit 0, sin errores).
- `npm --prefix apps/web run build` → PASS (`✓ built in 11.21s`; único warning pre-existente de chunks >500 kB).
- `grep -nE 'Tenant:|Branch:|User:|Cerrar sesión|ShellHeader|<header' apps/web/src/shared/layout/AppLayout.tsx` → exit 1, sin coincidencias.
- `test ! -e apps/web/src/shared/layout/ShellHeader.tsx` → exit 0 (archivo eliminado).
- `grep -n 'Cerrar sesión' apps/web/src/features/shell/navigation.ts` → línea 125 presente (invariante de logout en sidebar).
- `git diff -- src/features/auth src/app/router.tsx` (desde `apps/web`) → salida vacía: auth store, bootstrap, token handling y router sin cambios; en `AppLayout.tsx` permanecen `useAuthBootstrap` (línea 25) y `useAuthStore` (línea 24). Cubre la invariante de auth.
- `grep -n 'ThemeToggle' apps/web/src/shared/layout/Sidebar.tsx` → líneas 8 (import) y 137 (`<ThemeToggle />` en el footer del sidebar). Cubre la invariante de theme toggle.
- Revisión visual del diff: `apps/web/src/shared/layout/AppLayout.tsx` conserva `Sidebar` desktop (`hidden lg:block w-60`), rama POS intacta y `MobileSidebar`; artefactos `dist/` regenerados por el build fueron revertidos a su estado previo para respetar el change surface.

## ROLLBACK

Revert the two files (`git checkout -- apps/web/src/shared/layout/AppLayout.tsx apps/web/src/shared/layout/ShellHeader.tsx`) to restore the global header. No migration or data change involved.

## Change Surface

```yaml
change_surface:
  allowed:
    - apps/web/src/shared/layout/AppLayout.tsx
    - apps/web/src/shared/layout/ShellHeader.tsx
  prohibited:
    - apps/web/src/features/auth/**
    - apps/web/src/features/shell/navigation.ts
    - apps/web/src/shared/layout/Sidebar.tsx
    - apps/web/src/app/router.tsx
    - backend/**, plugins/**, vendor/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Desktop non-POS pages lose the global header block.
  indirect: []
  must_not_affect:
    - sidebar navigation / logout
    - POS layout and mobile drawer
    - auth store and bootstrap
    - theme toggle
```

## Composition

```yaml
composition:
  requires_aspecs: ["0025-pos-default-mobile-shell"]
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: []
```

## Traceability

- Requirement: "borra esto" — remove the Tenant/Branch/User + user + logout header block.
- owner: agent
- approver: lucas
- Commit: pending
- Deployment: pending
- Verificación independiente: `VERIFIER.md` modo `verify-run` → `PASS` (tras añadir las pruebas explícitas de auth y theme toggle).
