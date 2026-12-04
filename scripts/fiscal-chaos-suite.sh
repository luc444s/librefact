#!/usr/bin/env bash
# Fiscal chaos suite launcher.
#
#   ./scripts/fiscal-chaos-suite.sh self-test
#   FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1 ./scripts/fiscal-chaos-suite.sh beta
#   FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1 ./scripts/fiscal-chaos-suite.sh beta --boleta-note-smoke -v
#
# The beta mode is intentionally gated. It only talks to SUNAT BETA through a
# local proxy that enforces one outbound submission every 10 seconds.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

MODE="${1:-self-test}"
if [[ "$MODE" != "self-test" && "$MODE" != "beta" ]]; then
  echo "Uso: $0 {self-test|beta} [opciones de fiscal_chaos_suite.py]" >&2
  exit 2
fi
shift || true

if [[ ! -x .venv/bin/python ]]; then
  echo "Falta .venv/bin/python. Ejecuta primero el instalador del proyecto." >&2
  exit 1
fi

if ! .venv/bin/python -c "import psycopg, httpx" >/dev/null 2>&1; then
  echo "Faltan dependencias Python (psycopg/httpx) en .venv." >&2
  exit 1
fi

if ! command -v php >/dev/null 2>&1; then
  echo "Falta PHP CLI (necesario para Greenter/SUNAT)." >&2
  exit 1
fi
# Do not use `php -m | grep -q`: with `set -o pipefail`, grep -q can close
# the pipe early and make the whole pipeline look failed via SIGPIPE.
if ! php -r 'exit(extension_loaded("soap") ? 0 : 1);' >/dev/null 2>&1; then
  echo "Falta PHP con extensión soap (necesaria para Greenter/SUNAT)." >&2
  echo "Instala php${PHP_VERSION:-8.3}-soap o habilita extension=soap en php.ini." >&2
  exit 1
fi

PG_BIN=""
for candidate in /usr/lib/postgresql/16/bin /usr/lib/postgresql/15/bin /usr/lib/postgresql/14/bin; do
  if [[ -x "$candidate/initdb" && -x "$candidate/pg_dump" ]]; then
    PG_BIN="$candidate"
    break
  fi
done
if [[ -z "$PG_BIN" ]]; then
  echo "No se encontró PostgreSQL (initdb/pg_dump/pg_ctl)." >&2
  exit 1
fi
export PATH="$PG_BIN:$PATH"

if [[ ! -x services/sunat-worker/target/release/sunat-worker ]]; then
  echo "[chaos] Compilando worker Rust..."
  cargo build --release --manifest-path services/sunat-worker/Cargo.toml
fi

if [[ "$MODE" == "beta" ]]; then
  if [[ "${FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA:-}" != "1" ]]; then
    cat >&2 <<'EOF'
BLOQUEADO: modo beta requiere confirmación explícita.

  export FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1
  ./scripts/fiscal-chaos-suite.sh beta

Este modo envía documentos reales al endpoint BETA de SUNAT a través del
proxy local con límite global de 1 documento cada 10 segundos. Nunca toca
producción y nunca usa la base librefact principal.
EOF
    exit 1
  fi
  .venv/bin/python scripts/fiscal_chaos_suite.py \
    --mode beta \
    --confirm-beta I_UNDERSTAND_REAL_SUNAT_BETA \
    "$@"
else
  .venv/bin/python scripts/fiscal_chaos_suite.py \
    --mode self-test \
    "$@"
fi
