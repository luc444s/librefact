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
