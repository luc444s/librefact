#!/bin/sh
set -eu

RUNTIME_SECRETS_FILE="${LIBREFACT_RUNTIME_SECRETS_FILE:-/run/librefact/runtime.env}"

i=0
while [ ! -s "$RUNTIME_SECRETS_FILE" ] && [ "$i" -lt 60 ]; do
  sleep 1
  i=$((i + 1))
done

if [ -s "$RUNTIME_SECRETS_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$RUNTIME_SECRETS_FILE"
  set +a
fi

if [ -z "${LIBREFACT_FISCAL_WORKER_TOKEN:-}" ]; then
  echo "[sunat-worker] missing LIBREFACT_FISCAL_WORKER_TOKEN and runtime secrets file is unavailable" >&2
  exit 1
fi

exec /usr/local/bin/sunat-worker
