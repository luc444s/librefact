#!/bin/sh
set -eu

# Los secretos fiscales se comparten con el host via bind mount ./secrets.
# El adaptador corre como root dentro del contenedor, pero los archivos deben
# quedar legibles por el UID/GID del host para que el adaptador local (dev)
# y herramientas del host puedan leerlos sin sudo.
SECRETS_UID="${DOCKER_UID:-1000}"
SECRETS_GID="${DOCKER_GID:-1000}"

fix_secrets_owner() {
  if [ -d /app/secrets ]; then
    # Solo ajustar las áreas que el adaptador GRE usa/escribe; no tocar otros secretos.
    mkdir -p /app/secrets/gre /app/secrets/sunat
    chown -R "$SECRETS_UID:$SECRETS_GID" /app/secrets/gre /app/secrets/sunat 2>/dev/null || true
  fi
}

fix_secrets_owner

# El código PHP crea archivos con modo 0600/0700 (correcto). Reaplicamos owner
# periódicamente para que los archivos nuevos también queden accesibles al host.
(
  while true; do
    sleep 5
    fix_secrets_owner
  done
) &
FIXER_PID=$!

"$@" &
APP_PID=$!

term() {
  kill -TERM "$APP_PID" "$FIXER_PID" 2>/dev/null || true
}
trap term INT TERM

wait "$APP_PID"
STATUS=$?
kill -TERM "$FIXER_PID" 2>/dev/null || true
wait 2>/dev/null || true
exit "$STATUS"
