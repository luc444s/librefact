# Despliegue Docker

Stack de cuatro servicios en un solo `docker-compose.yml`:

- `app`: nginx + FastAPI en un solo contenedor (`http://localhost:8098`).
- `db`: PostgreSQL 16 con volumen persistente.
- `greenter-adapter`: adaptador PHP/Greenter en `:8099` (interno).
- `sunat-worker`: worker Rust de trabajos fiscales (interno, health `:9108`).

## Arranque

En el primer despliegue, genera los secretos de plataforma antes de levantar el
stack:

```bash
python3 scripts/bootstrap-env.py
npm run bootstrap:check
docker compose up -d --build
```

El bootstrap crea `.env` desde `.env.example` si no existe, genera únicamente
los secretos faltantes y deja el archivo con permisos `0600`. Nunca
sobrescribe secretos ya establecidos. La app no escribe secretos en runtime.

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

El bootstrap genera y mantiene estables:

- `SYSTUTOR_JWT_SECRET_KEY`
- `NUBEFACT_TOKEN_PEPPER`
- `LIBREFACT_GRE_SECRET_KEY`
- `LIBREFACT_FISCAL_WORKER_TOKEN` (compartido entre `app` y `sunat-worker`)

No cambies esos cuatro valores después de inicializar la plataforma sin un plan
de rotación: invalidarías sesiones, hashes de tokens Nubefact o credenciales GRE
cifradas.

Otras variables importantes:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `APP_PORT` (por defecto `8098`)
- `SYSTUTOR_SEED_*`
- `SYSTUTOR_ENABLED_PLUGINS`

Los certificados, credenciales GRE y caché de tokens se comparten mediante el
volumen `./secrets` montado en `/app/secrets`.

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
