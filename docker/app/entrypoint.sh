#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH="/app:/app/vendor/systutor-core:/app/vendor/systutor-core/src${PYTHONPATH:+:$PYTHONPATH}"
export SYSTUTOR_PLUGINS_DIR="${SYSTUTOR_PLUGINS_DIR:-/app/plugins}"
export LIBREFACT_RUNTIME_SECRETS_FILE="${LIBREFACT_RUNTIME_SECRETS_FILE:-/run/librefact/runtime.env}"

mkdir -p "$(dirname "$LIBREFACT_RUNTIME_SECRETS_FILE")"
echo "[app] ensuring runtime secrets"
python /app/scripts/bootstrap-env.py \
    --env-file "$LIBREFACT_RUNTIME_SECRETS_FILE" \
    --example /dev/null
set -a
# shellcheck disable=SC1090
. "$LIBREFACT_RUNTIME_SECRETS_FILE"
set +a

cd /app/vendor/systutor-core

echo "[app] waiting for database"
python - <<'PY'
import os
import time

from sqlalchemy.engine import make_url

url = make_url(os.environ["SYSTUTOR_DATABASE_URL"])

for attempt in range(1, 61):
    try:
        import psycopg

        with psycopg.connect(
            dbname=url.database,
            user=url.username,
            password=url.password,
            host=url.host,
            port=url.port or 5432,
            connect_timeout=3,
        ):
            break
    except Exception as exc:  # noqa: BLE001 - retry until the database is ready
        print(f"[app] database not ready ({attempt}/60): {exc}", flush=True)
        time.sleep(2)
else:
    raise SystemExit("[app] database unavailable after 120s")
PY

echo "[app] applying core migrations"
alembic upgrade head

echo "[app] seeding core data and plugins"
python /app/docker/app/init.py

echo "[app] starting nginx and uvicorn"
nginx -g "daemon off;" &
NGINX_PID=$!

uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --workers "${UVICORN_WORKERS:-1}" &
UVICORN_PID=$!

trap 'kill -TERM "$NGINX_PID" "$UVICORN_PID" 2>/dev/null || true' TERM INT

set +e
wait -n "$NGINX_PID" "$UVICORN_PID"
STATUS=$?
set -e

kill -TERM "$NGINX_PID" "$UVICORN_PID" 2>/dev/null || true
wait 2>/dev/null || true

exit "$STATUS"
