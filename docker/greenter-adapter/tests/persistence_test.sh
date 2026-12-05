#!/bin/sh
set -eu

ROOT=$(mktemp -d)
PROJECT="librefact-persistence-$$"
cleanup() {
  docker compose -p "$PROJECT" -f "$ROOT/compose.yml" down -v --remove-orphans >/dev/null 2>&1 || true
  docker volume rm "$PROJECT-fiscal" >/dev/null 2>&1 || true
  rm -rf "$ROOT"
}
trap cleanup EXIT INT TERM
mkdir -p "$ROOT/legacy/gre/nested" "$ROOT/legacy/sunat"
printf 'legacy' > "$ROOT/legacy/gre/nested/credential.json"
printf 'certificate' > "$ROOT/legacy/sunat/certificate.pem"
chmod 0700 "$ROOT/legacy/gre" "$ROOT/legacy/gre/nested" "$ROOT/legacy/sunat"
chmod 0600 "$ROOT/legacy/gre/nested/credential.json" "$ROOT/legacy/sunat/certificate.pem"
KEY=$(php -r 'echo base64_encode(str_repeat("p",32));')
cat > "$ROOT/compose.yml" <<EOF
services:
  adapter:
    image: librefact-greenter-adapter
    network_mode: none
    environment:
      LIBREFACT_GRE_SECRET_KEY: $KEY
    volumes:
      - fiscal:/app/secrets
      - $ROOT/legacy:/app/secrets-legacy:ro
    command: ["sh", "-c", "test \"\$(cat /app/secrets/gre/existing)\" = destination && test \"\$(cat /app/secrets/gre/nested/credential.json)\" = legacy && test \"\$(stat -c %a /app/secrets/gre/nested)\" = 700 && test \"\$(stat -c %a /app/secrets/gre/nested/credential.json)\" = 600"]
volumes:
  fiscal:
    external: true
    name: $PROJECT-fiscal
EOF
docker volume create "$PROJECT-fiscal" >/dev/null
docker run --rm -v "$PROJECT-fiscal:/data" alpine sh -c 'mkdir -m 700 /data/gre; printf destination > /data/gre/existing; chmod 600 /data/gre/existing; chown 123:456 /data/gre/existing'
docker compose -p "$PROJECT" -f "$ROOT/compose.yml" run --rm adapter
OWNER=$(docker run --rm -v "$PROJECT-fiscal:/data:ro" alpine stat -c '%u:%g:%a' /data/gre/existing)
[ "$OWNER" = '123:456:600' ]
docker compose -p "$PROJECT" -f "$ROOT/compose.yml" run --rm adapter
docker run --rm -v "$PROJECT-fiscal:/data:ro" alpine sh -c 'test "$(cat /data/gre/existing)" = destination && test "$(cat /data/sunat/certificate.pem)" = certificate'
echo "persistence tests: PASS"
