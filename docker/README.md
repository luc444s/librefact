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

La primera vez el contenedor `app`:

1. espera a PostgreSQL,
2. aplica las migraciones core con Alembic,
3. crea el tenant demo, el usuario admin y los permisos,
4. migra y habilita los plugins configurados,
5. arranca nginx y uvicorn.

Credenciales iniciales (configurables por entorno):

```text
usuario:  admin@example.com
password: ChangeMe123!
```

## Variables

Copia `docker/compose.env.example` a `.env` o exporta las variables antes de
levantar el stack. Docker Compose también lee el `.env` local si existe.

Variables importantes:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `APP_PORT` (por defecto `8098`)
- `SYSTUTOR_JWT_SECRET_KEY`
- `SYSTUTOR_SEED_*`
- `SYSTUTOR_ENABLED_PLUGINS`
- `NUBEFACT_TOKEN_PEPPER`, `LIBREFACT_GRE_SECRET_KEY`
- `LIBREFACT_FISCAL_WORKER_TOKEN` (debe coincidir entre `app` y `sunat-worker`)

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
