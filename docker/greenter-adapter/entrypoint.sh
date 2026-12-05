#!/bin/sh
set -eu

SECRETS_UID="${DOCKER_UID:-1000}"
SECRETS_GID="${DOCKER_GID:-1000}"
RUNTIME_ENV_FILE="${LIBREFACT_RUNTIME_ENV_FILE:-/run/librefact/runtime.env}"
LEGACY_SECRETS_DIR="${LIBREFACT_LEGACY_SECRETS_DIR:-/app/secrets-legacy}"
SECRETS_DIR="${LIBREFACT_SECRETS_DIR:-/app/secrets}"

fail_secret_key() {
  echo "greenter-entrypoint: LIBREFACT_GRE_SECRET_KEY missing or invalid" >&2
  exit 78
}

load_secret_key() {
  if [ "${LIBREFACT_GRE_SECRET_KEY+x}" != x ]; then
    [ -f "$RUNTIME_ENV_FILE" ] || fail_secret_key
    matches=$(grep -c '^LIBREFACT_GRE_SECRET_KEY=' "$RUNTIME_ENV_FILE" || true)
    [ "$matches" -eq 1 ] || fail_secret_key
    malformed=$(grep -c '^[[:space:]]*LIBREFACT_GRE_SECRET_KEY' "$RUNTIME_ENV_FILE" || true)
    [ "$malformed" -eq 1 ] || fail_secret_key
    LIBREFACT_GRE_SECRET_KEY=$(sed -n 's/^LIBREFACT_GRE_SECRET_KEY=//p' "$RUNTIME_ENV_FILE")
    export LIBREFACT_GRE_SECRET_KEY
  fi

  php -r '$v=getenv("LIBREFACT_GRE_SECRET_KEY"); $d=is_string($v)?base64_decode($v,true):false; exit(is_string($d)&&strlen($d)===32?0:1);' \
    || fail_secret_key
}

copy_legacy_tree() {
  area="$1"
  source="$LEGACY_SECRETS_DIR/$area"
  destination="$SECRETS_DIR/$area"
  mkdir -p "$destination"
  chown "$SECRETS_UID:$SECRETS_GID" "$destination" 2>/dev/null || true
  chmod 0700 "$destination"
  [ -d "$source" ] || return 0

  find "$source" -type d -print | while IFS= read -r directory; do
    relative=${directory#"$source"}
    target="$destination$relative"
    if [ ! -e "$target" ]; then
      mkdir "$target"
      chown --reference="$directory" "$target" 2>/dev/null || true
    fi
    chmod 0700 "$target"
  done
  find "$source" -type f -print | while IFS= read -r file; do
    relative=${file#"$source"}
    target="$destination$relative"
    if [ ! -e "$target" ]; then
      cp -p "$file" "$target"
      chmod 0600 "$target"
    fi
  done
}

load_secret_key
copy_legacy_tree gre
copy_legacy_tree sunat

exec "$@"
