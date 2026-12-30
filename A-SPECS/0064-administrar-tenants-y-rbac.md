# A.SPEC 0064 — Administrar tenants y su RBAC desde el panel

> `risk: high` — Cambia el plano global de tenancy, agrega persistencia y habilita operaciones cross-tenant exclusivamente para administradores de plataforma.

## WHY

El kernel ya persiste tenants y aplica aislamiento por `tenant_id`, pero no ofrece una superficie administrativa para listar, crear, activar o desactivar organizaciones ni para gestionar sus usuarios, roles y permisos desde un único panel. Hoy esas operaciones requieren intervención directa sobre base de datos y las pantallas existentes solo operan sobre el tenant de la sesión.

## WHAT

Un usuario autenticado con `core.platform.admin` puede abrir `/app/tenants`, listar y buscar todos los tenants, activar/desactivar tenants, y administrar los usuarios y permisos de roles del tenant seleccionado. La API conserva la creación de tenants. Las operaciones cross-tenant se realizan mediante endpoints explícitos de administración de plataforma, se validan contra el tenant objetivo y quedan auditadas. Un usuario sin `core.platform.admin` no puede descubrir ni modificar tenants ajenos.

## SCOPE

- Extender `Tenant` con `domain` y `site_suffix`, ambos opcionales y con unicidad cuando contienen valor.
- API `/api/v1/core/tenants` para listar, crear, activar y desactivar tenants.
- API anidada para listar/crear usuarios del tenant objetivo, asignar roles del mismo tenant, listar roles y editar sus permisos.
- Al crear un tenant, crear atómicamente un branch principal `MAIN` y un rol `tenant_admin`; el usuario inicial es opcional y, si se proporciona, recibe ese rol.
- Aprovisionar idempotentemente la estructura fiscal base `F001`, `B001`, `N001` y las series `F001` de notas de crédito/débito, todas activas, predeterminadas y con correlativo inicial/siguiente `1`; no copiar RUC, certificados, credenciales ni correlativos consumidos.
- El rol `tenant_admin` recibe todos los permisos existentes de dominio de plugins (`configuracion.*`, `ventas.*`, `gre.*`, `nubefact_compat.*`, `crm.*`, `stock.*`, `fiscal_*`, etc.) más permisos core no administrativos (sesión, carga del runtime, auditoría, eventos, sucursales, documentos y firmas), siempre existentes y determinísticamente ordenados. Se excluyen explícitamente la administración de plataforma/tenants (`core.platform.admin`), plugins (`core.plugin.read`, `core.plugin.manage`), usuarios (`core.user.manage`, `core.users.*`) y roles/permisos (`core.role.manage`, `core.roles.*`, `core.permission.manage`).
- Validar slug normalizado, email globalmente único, dominio/sufijo normalizados y referencias de roles estrictamente pertenecientes al tenant objetivo.
- Auditar creación, cambio de estado, creación de usuario, asignación de roles y actualización de permisos sin registrar contraseñas.
- UI responsive inspirada en `docs/tenants-module.html`, usando los componentes y tokens existentes: tabla/búsqueda, estado y diálogo con pestañas Usuarios/Roles.
- En la pestaña Roles, seleccionar un rol y editar sus permisos; la asignación de roles a usuarios no se expone en esta pantalla.
- Ocultar navegación y proteger ruta/API si falta `core.platform.admin`.
- Tests backend de autorización, contrato, atomicidad, unicidad, aislamiento y auditoría; tests frontend del API y de las funciones puras relevantes de presentación.
- Documentar la nueva API pública del kernel.

## OUT OF SCOPE

- Login que permita cambiar de tenant o impersonación.
- Eliminación física de tenants, usuarios o roles.
- DNS real, certificados TLS, aprovisionamiento de hosting o validación de propiedad de dominio.
- Cuotas ejecutables de almacenamiento, aplicaciones o cantidad de usuarios.
- Migrar datos históricos entre tenants.
- Cambiar APIs tenant-scoped existentes de Usuarios, Roles o Sucursales.
- Cambios en plugins de negocio distintos del aprovisionador estructural de Configuración.

## CONTRACT

Precondiciones:

- Toda ruta nueva requiere usuario autenticado, tenant de sesión válido y permiso efectivo `core.platform.admin`.
- `name` no vacío; `slug` en minúsculas con patrón `^[a-z0-9]+(?:-[a-z0-9]+)*$`.
- `domain` y `site_suffix` se almacenan en minúsculas, sin esquema, path ni slash final; pueden ser nulos.
- Todo `role_id` recibido debe pertenecer al `tenant_id` de la URL.
- Los permisos asignados deben existir en el catálogo global.

Postcondiciones:

- `GET /api/v1/core/tenants` devuelve todos los tenants, con `id`, `name`, `slug`, `domain`, `site_suffix`, `active`, timestamps y conteos de usuarios/roles.
- `POST /api/v1/core/tenants` crea tenant + branch `MAIN` + rol `tenant_admin` + usuario inicial + plantilla fiscal estructural en una transacción. El rol recibe solo permisos ya existentes del conjunto tenant-scoped definido en SCOPE, nunca `core.platform.admin`; ante cualquier error no persiste ninguna parte.
- `POST /api/v1/core/tenants/{id}/enable|disable` cambia únicamente `is_active`; desactivar el tenant actual del actor está rechazado con `400` para evitar auto-bloqueo accidental.
- Las rutas anidadas solo leen o mutan usuarios y roles cuyo `tenant_id` coincide con `{id}`; referencias cruzadas responden `404` o `400` sin revelar datos del otro tenant.
- Ningún endpoint serializa `password_hash` ni contraseña plana.
- Cada mutación exitosa genera un registro de auditoría con actor, tenant objetivo en detalles y entidad afectada.
- La UI invalida sus queries tras mutaciones y presenta errores sin perder el formulario.

## INVARIANTS

```yaml
invariants:
  - Las APIs existentes /api/v1/core/users, roles y branches continúan limitadas al tenant de la sesión.
  - Un usuario sin core.platform.admin recibe 403 y no puede enumerar tenants.
  - Un rol o usuario de un tenant nunca puede asignarse ni modificarse desde otro tenant.
  - La autenticación y el bootstrap del contexto tenant actual conservan su contrato.
  - Las contraseñas y hashes nunca aparecen en respuestas, auditoría ni logs.
  - Los plugins y dominios de negocio no cambian su comportamiento ni dependencias.
  - Las migraciones existentes conservan una cadena Alembic lineal y reversible.
```

## VERIFICATION

Ejecutar exactamente, en este orden:

1. `cd vendor/systutor-core && ../../.venv/bin/ruff check .`
2. `cd vendor/systutor-core && ../../.venv/bin/pyright`
3. `cd vendor/systutor-core && ../../.venv/bin/python -m pytest tests/test_tenants_management_api.py tests/test_tenant_isolation.py tests/test_core_management_apis.py -q`
4. `cd vendor/systutor-core && ../../.venv/bin/python -m pytest tests/test_tenants_migration.py -q` — debe ejecutar `upgrade`, `downgrade` y segundo `upgrade` de la revisión nueva sobre una base temporal y comprobar columnas/índices.
5. `cd apps/web && npm test -- --run src/tenants.test.ts`
6. `cd apps/web && npm run build`

## ROLLBACK

1. Retirar la ruta y navegación frontend y los endpoints nuevos.
2. Ejecutar el downgrade Alembic de la revisión nueva; elimina índices y columnas `domain`/`site_suffix` sin tocar tenants existentes.
3. Revertir modelo, schemas, servicios, tests y documentación de esta A.SPEC.
4. La reversibilidad física queda demostrada por `tests/test_tenants_migration.py`, que ejecuta downgrade y re-upgrade; no basta inspección estática.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0064-administrar-tenants-y-rbac.md
    - vendor/systutor-core/migrations/versions/20261202_0011_tenant_domains.py
    - vendor/systutor-core/src/systutor/kernel/tenants/models.py
    - vendor/systutor-core/src/systutor/api/v1/core/__init__.py
    - vendor/systutor-core/src/systutor/api/v1/core/schemas.py
    - vendor/systutor-core/src/systutor/api/v1/core/tenants.py
    - vendor/systutor-core/src/systutor/api/v1/core/services/tenants.py
    - vendor/systutor-core/tests/test_tenants_management_api.py
    - vendor/systutor-core/tests/test_tenants_migration.py
    - vendor/systutor-core/README.md
    - apps/web/src/app/router.tsx
    - apps/web/src/features/shell/navigation.ts
    - apps/web/src/features/core-management/api.ts
    - apps/web/src/features/tenants/TenantsPage.tsx
    - apps/web/src/tenants.test.ts
    - apps/web/src/features/auth/LoginPage.tsx
    - plugins/configuracion/backend/plugin.py
    - plugins/configuracion/backend/services.py
  prohibited:
    - services/greenter-adapter/
    - vendor/systutor-core/src/systutor/kernel/auth/
    - vendor/systutor-core/src/systutor/api/v1/core/users.py
    - vendor/systutor-core/src/systutor/api/v1/core/roles.py
    - vendor/systutor-core/src/systutor/api/v1/core/branches.py
    - apps/web/src/features/settings/
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Modelo y migración de tenants
    - API global de administración de tenants y RBAC anidado
    - Página, ruta y navegación de tenants
  indirect:
    - Catálogo global de permisos y relaciones existentes usuario-rol
    - Auditoría de acciones administrativas
    - Construcción del frontend
  must_not_affect:
    - APIs tenant-scoped existentes de usuarios, roles y sucursales
    - Autenticación y contexto tenant de sesión
    - Plugins y flujos de negocio
    - Confidencialidad de credenciales
    - Cadena y reversibilidad de migraciones
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with:
    - RBAC y tenant isolation existentes del kernel
  systemic_invariants:
    - La administración cross-tenant existe solo detrás de core.platform.admin.
    - Las APIs ordinarias permanecen tenant-scoped.
  composition_checks:
    - cd vendor/systutor-core && python3 -m pytest tests/test_tenants_management_api.py tests/test_tenant_isolation.py tests/test_core_management_apis.py -q
    - cd apps/web && npm run build
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - vendor/systutor-core/src/systutor/api/v1/core/services/tenants.py
    - apps/web/src/features/tenants/TenantsPage.tsx
```

## Traceability

- Requirement: Solicitud del usuario de convertir el prototipo `docs/tenants-module.html` en un módulo de tenants con control de roles.
- owner: OpenCode / GPT-5.6 Sol
- approver: Lucas (humano; aprobación requerida por `risk: high` antes de integrar/desplegar)
- Commit: pendiente
- Deployment: pendiente

## Definition of Done

- [ ] Objective satisfied
- [ ] Scope respected
- [ ] Contract satisfied
- [ ] Independent falsable truth exists now
- [ ] Invariants preserved
- [ ] Verification passed
- [ ] Rollback / compensation is honest
- [ ] Composition checks passed when applicable
- [ ] No unrelated changes
- [ ] Structural constraints respected
- [ ] Traceability established
