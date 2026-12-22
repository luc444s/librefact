# Despliegue Docker

Stack de cuatro servicios en un solo `docker-compose.yml`:

- `app`: nginx + FastAPI en un solo contenedor (`http://localhost:8098`).
- `db`: PostgreSQL 16 con volumen persistente.
- `greenter-adapter`: adaptador PHP/Greenter en `:8099` (interno).
- `sunat-worker`: worker Rust de trabajos fiscales (interno, health `:9108`).

## Arranque

```bash
docker compose up -d --build
```

Los secretos internos de plataforma (`JWT`, worker token, pepper Nubefact y
clave GRE) se generan una sola vez al primer arranque dentro del volumen
`runtime_secrets`. `app`, `sunat-worker` y `greenter-adapter` comparten ese
volumen; no necesitas declararlos en `app.env` ni en `.env`.

También puedes pre-generarlos en el host si lo prefieres:

```bash
python3 scripts/bootstrap-env.py
npm run bootstrap:check
```

La primera vez el contenedor `app`:

1. espera a PostgreSQL,
2. aplica las migraciones core con Alembic,
3. crea el tenant demo, el usuario admin y los permisos,
4. migra y habilita los plugins configurados,
5. arranca nginx y uvicorn.

Credenciales iniciales: se toman de `SYSTUTOR_SEED_ADMIN_*`. Cámbialas en
`.env` antes del primer arranque en producción.

## Variables

Usa el único ejemplo de producción, `.env.example` en la raíz del repo.
Reemplaza los valores `change-me` que no genera el bootstrap, especialmente
`POSTGRES_PASSWORD` y `SYSTUTOR_SEED_ADMIN_PASSWORD`.

El bootstrap de runtime gestiona dentro del volumen `runtime_secrets`:

- `SYSTUTOR_JWT_SECRET_KEY`
- `NUBEFACT_TOKEN_PEPPER`
- `LIBREFACT_GRE_SECRET_KEY`
- `LIBREFACT_FISCAL_WORKER_TOKEN` (compartido entre `app` y `sunat-worker`)

Si defines alguno en `app.env`/`.env`, se respeta y se copia al volumen. Si no,
se genera. No borres ni recrees el volumen `runtime_secrets` sin un plan de
rotación: invalidarías sesiones, hashes de tokens Nubefact o credenciales GRE
cifradas.

Otras variables importantes:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `APP_PORT` (por defecto `8098`)
- `SYSTUTOR_SEED_*`
- `SYSTUTOR_ENABLED_PLUGINS`

## Entorno fiscal: sin valores implícitos

El entorno fiscal es propiedad del despliegue. La app y el adaptador ya no
eligen un entorno por defecto: si falta la variable, fallan cerrado.

- `LIBREFACT_SUNAT_ENV=BETA|PRODUCTION` — emisión de facturas, boletas y notas.
- `LIBREFACT_GRE_ENVIRONMENT=BETA|PRODUCTION|...` — guías de remisión.
- `LIBREFACT_ALLOW_PRODUCTION=1` — el adaptador exige esta habilitación
  explícita para emitir en `PRODUCTION`; sin ella responde
  `PRODUCTION_NOT_ALLOWED`.

`BETA` en GRE significa **sandbox de Nubefact**, no el beta de SUNAT
producción. Cambiar cualquiera de estas variables requiere recrear los
contenedores (`docker compose up -d --force-recreate app greenter-adapter`);
`restart` no recarga `env_file`.

Los certificados, credenciales GRE y caché de tokens se comparten mediante el
host bind `./secrets` montado en `/app/secrets`. Puede empezar vacío: el
certificado no es requisito de arranque y se sube después desde Configuración.
El bind se conserva para que esos archivos sobrevivan a la recreación del
contenedor.

Para que esos archivos no queden como `root` (y el adaptador local de dev pueda
leerlos), configura `DOCKER_UID`/`DOCKER_GID` en `.env` con el UID/GID de tu
usuario (`id -u` / `id -g`). El entrypoint de `greenter-adapter` ajusta el
owner de `./secrets/gre` y `./secrets/sunat` al arrancar y periódicamente.

## Redeploy sin dejar el worker parado

Un redeploy que solo recrea `app` puede dejar `sunat-worker` detenido hasta
reiniciarlo a mano. El worker no falla: queda sin arrancar.

Incluye siempre el worker en el redeploy, o recrea el stack completo:

```bash
docker compose up -d --build
# o, si solo tocas app/adapter:
docker compose up -d --build --force-recreate app greenter-adapter sunat-worker
```

`sunat-worker` declara `depends_on.app.restart: true`, por lo que Compose
también lo reinicia cuando `app` se recrea dentro de la misma operación.

## Onboarding fiscal automático

El onboarding fiscal automático (A.SPEC 0090) provisiona el usuario
secundario SUNAT con Playwright y luego importa el certificado del tenant. Para
que un despliegue quede operativo, revisa lo siguiente antes de exponer la
pantalla de bienvenida:

### Variables

- `LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC` (`1` = DNI por defecto; `4` carné
  de extranjería, `7` pasaporte).
- `LIBREFACT_ONBOARDING_SECONDARY_DNI` (obligatorio; el número de documento).
- `LIBREFACT_ONBOARDING_SECONDARY_NOMBRES` y
  `LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS` (obligatorios solo si el tipo de
  documento no es DNI).
- `LIBREFACT_ONBOARDING_SECONDARY_EMAIL` (opcional; si falta se usa el email del
  usuario autenticado que completa el onboarding).
- `LIBREFACT_ONBOARDING_SECONDARY_USER` (obligatorio; usuario SOL secundario de
  exactamente 8 caracteres).
- `LIBREFACT_ONBOARDING_SECONDARY_PASS` (obligatorio; clave de 8 a 12
  caracteres admitidos por SUNAT).
- `LIBREFACT_ONBOARDING_TIMEOUT_SECONDS` (timeout de la provisión; por defecto
  `300`, nginx cubre hasta 600s).
- `LIBREFACT_AUTOMATION_PYTHON` (intérprete que ejecuta `automation/`; si falta
  usa `automation/.venv/bin/python` y luego el Python de la app).

No guardes estos valores en el repositorio; configúralos en `.env` por
despliegue. El preflight nunca imprime sus valores.

### Red `egress`

El servicio `app` debe pertenecer a las redes `default` y `egress` de
`docker-compose.yml`. `default` es interna; `egress` es la que permite salir
por HTTPS hacia `e-menu.sunat.gob.pe` (SUNAT) y `cdt.reniec.gob.pe` (Reniec).
Sin `egress`, la provisión del usuario secundario falla por falta de
conectividad.

### Rebuild y migración

La imagen `app` instala Playwright con Firefox y copia el script de preflight.
Tras cambiar variables o código, recrea los contenedores afectados (incluido
`sunat-worker`):

```bash
docker compose up -d --build
# o, si solo cambias app/adaptador:
docker compose up -d --build --force-recreate app greenter-adapter sunat-worker
```

El entrypoint de `app` aplica las migraciones del core y de los plugins al
arrancar, incluida la migración `0010` de `configuracion` que crea
`cfg_fiscal_onboarding`. No hace falta ejecutarla a mano.

### Preflight de despliegue

El script `scripts/onboarding-deploy-check.py` es de solo lectura: no autentica
en SUNAT ni crea usuarios, requests o certificados. Verifica la configuración
de la identidad secundaria, que el intérprete de automatización importe
Playwright y tenga Firefox, que el adaptador responda, que la migración `0010`
esté aplicada y (salvo `--skip-network`) la salida HTTPS hacia SUNAT y Reniec.

```bash
docker compose exec app python /app/scripts/onboarding-deploy-check.py
# salida JSON o sin chequeo de red:
docker compose exec app python /app/scripts/onboarding-deploy-check.py --json
docker compose exec app python /app/scripts/onboarding-deploy-check.py --skip-network
```

Devuelve `0` solo si todos los checks pasan y `1` si alguno falla. `--timeout`
ajusta el timeout en segundos (por defecto 10). La salida no incluye
contraseñas, DNI ni URLs con credenciales.

### Prueba manual real de onboarding

Con el preflight en verde:

1. Usa un tenant sin certificado configurado (aparecerá la pantalla de
   bienvenida).
2. Entra con un usuario que tenga el permiso `configuracion.certificate.manage`.
3. Completa RUC, usuario SOL y contraseña SOL del tenant.
4. Espera a que termine la provisión y confirma que el certificado aparece en
   Configuración.

## Comandos útiles

```bash
docker compose logs -f app
docker compose logs -f sunat-worker
docker compose logs -f greenter-adapter
docker compose exec app bash
docker compose down          # conserva la base de datos
docker compose down -v       # borra también los volúmenes
```

El worker puede escalar de forma independiente (`docker compose up -d --scale
sunat-worker=2`) porque sincroniza leases en PostgreSQL. El adaptador conviene
mantenerlo en una sola réplica salvo que compartas su volumen de tokens.
