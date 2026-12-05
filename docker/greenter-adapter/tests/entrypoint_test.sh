#!/bin/sh
set -eu

ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT
ENTRYPOINT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)/entrypoint.sh
KEY=$(php -r 'echo base64_encode(str_repeat("k",32));')

run_ok() {
  env -u LIBREFACT_GRE_SECRET_KEY LIBREFACT_RUNTIME_ENV_FILE="$ROOT/runtime.env" \
    LIBREFACT_SECRETS_DIR="$ROOT/destination" LIBREFACT_LEGACY_SECRETS_DIR="$ROOT/legacy" \
    sh "$ENTRYPOINT" sh -c "$1"
}
printf 'OTHER_SECRET=must-not-export\nLIBREFACT_GRE_SECRET_KEY=%s\n' "$KEY" > "$ROOT/runtime.env"
run_ok '[ "$LIBREFACT_GRE_SECRET_KEY" = "'"$KEY"'" ] && [ "${OTHER_SECRET+x}" != x ]'

printf 'LIBREFACT_GRE_SECRET_KEY=%s\n' "$(php -r 'echo base64_encode(str_repeat("f",32));')" > "$ROOT/runtime.env"
LIBREFACT_GRE_SECRET_KEY="$KEY" LIBREFACT_RUNTIME_ENV_FILE="$ROOT/runtime.env" \
  LIBREFACT_SECRETS_DIR="$ROOT/destination" sh "$ENTRYPOINT" sh -c '[ "$LIBREFACT_GRE_SECRET_KEY" = "'"$KEY"'" ]'

for content in '' 'LIBREFACT_GRE_SECRET_KEY=not-base64' 'LIBREFACT_GRE_SECRET_KEY=c2hvcnQ='; do
  printf '%s\n' "$content" > "$ROOT/runtime.env"
  if run_ok ':' >/dev/null 2>&1; then echo "expected invalid key rejection" >&2; exit 1; fi
done
printf 'LIBREFACT_GRE_SECRET_KEY=%s\nLIBREFACT_GRE_SECRET_KEY=%s\n' "$KEY" "$KEY" > "$ROOT/runtime.env"
if run_ok ':' >/dev/null 2>&1; then echo "expected duplicate rejection" >&2; exit 1; fi
printf ' LIBREFACT_GRE_SECRET_KEY=%s\n' "$KEY" > "$ROOT/runtime.env"
if run_ok ':' >/dev/null 2>&1; then echo "expected malformed line rejection" >&2; exit 1; fi

echo "entrypoint tests: PASS"
