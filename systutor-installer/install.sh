#!/bin/bash
# install.sh — systutor-installer CLI v2.0
# Instala tu set de programación completo: tools, systutor, dotfiles, ADD.
#
# Uso:
#   bash install.sh <comando> [opciones]
#   ./install.sh --help
#
# Comandos:
#   systutor    Instalar systutor-core + systutor-shell
#   add         Instalar Atomic-Driven-Development (ADD)
#   start       Configurar y arrancar frontend + backend
#   tools       Instalar herramientas de desarrollo
#   dotfiles    Instalar configuraciones de shell
#   all         Instalar todo
#   diag        Diagnóstico del entorno

set -euo pipefail

# ── Resolver ruta del script (funciona con symlinks) ────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# ── Cargar librerías ────────────────────────────────────────────────────────
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"
# shellcheck source=lib/config.sh
source "$SCRIPT_DIR/lib/config.sh"

# ── Cargar comandos ─────────────────────────────────────────────────────────
# shellcheck source=commands/systutor.sh
source "$SCRIPT_DIR/commands/systutor.sh"
# shellcheck source=commands/tools.sh
source "$SCRIPT_DIR/commands/tools.sh"
# shellcheck source=commands/dotfiles.sh
source "$SCRIPT_DIR/commands/dotfiles.sh"
# shellcheck source=commands/add.sh
source "$SCRIPT_DIR/commands/add.sh"
# shellcheck source=commands/start.sh
source "$SCRIPT_DIR/commands/start.sh"

# ── Diagnóstico ─────────────────────────────────────────────────────────────
cmd_diag() {
  step "Diagnóstico del entorno"

  local platform arch pm
  platform="$(get_platform)"
  arch="$(get_arch)"
  pm="$(detect_pkg_manager)"

  printf "  ${BOLD}%-15s${RESET} %s\n" "Plataforma:" "$platform"
  printf "  ${BOLD}%-15s${RESET} %s\n" "Arquitectura:" "$arch"
  printf "  ${BOLD}%-15s${RESET} %s\n" "Pkg manager:" "$pm"
  printf "  ${BOLD}%-15s${RESET} %s\n" "Shell:" "$SHELL"
  printf "  ${BOLD}%-15s${RESET} %s\n" "Home:" "$HOME"
  echo ""

  # Tools
  step "Herramientas detectadas"
  printf "  ${BOLD}%-20s %-30s${RESET}\n" "TOOL" "ESTADO"
  echo "  ─────────────────────────────────────────────"
  for entry in "${TOOLS[@]}"; do
    IFS=':' read -r name desc req <<< "$entry"
    if have "$name"; then
      local ver
      ver="$($name --version 2>/dev/null | head -1 || echo "?")"
      printf "  ${GREEN}✓${RESET} %-20s ${DIM}%s${RESET}\n" "$name" "$ver"
    elif [ "$req" = "1" ]; then
      printf "  ${RED}✗${RESET} %-20s ${RED}REQUERIDO — no encontrado${RESET}\n" "$name"
    else
      printf "  ${DIM}○${RESET} %-20s ${DIM}opcional — no encontrado${RESET}\n" "$name"
    fi
  done
  echo ""

  # Termux warnings
  if is_termux; then
    warn "Termux detectado: usa 'pkg install' en lugar de apt"
    have clang || warn "clang no encontrado — necesario para compilar asyncpg"
    have pg_config || warn "pg_config no encontrado — necesario para asyncpg"
  fi

  # Git
  if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    log "Directorio actual: repo git ($(basename "$(git rev-parse --show-toplevel)"))"
  else
    info "Directorio actual: no es un repo git"
  fi
}

# ── All ──────────────────────────────────────────────────────────────────────
cmd_all() {
  step "Instalación completa"

  local target="$INSTALL_ROOT"
  local systutor_args=()
  local add_args=()
  local start_args=()

  while [ $# -gt 0 ]; do
    case "$1" in
      --core|--shell|--no-dashboard)
        systutor_args+=("$1")
        shift
        ;;
      --web-dir)
        systutor_args+=("$1" "$2")
        start_args+=("$1" "$2")
        shift 2
        ;;
      y|yes|Y|YES|n|no|N|NO)
        shift
        ;;
      -*)
        systutor_args+=("$1")
        shift
        ;;
      *)
        if [ "$target" = "$INSTALL_ROOT" ]; then
          target="$1"
          systutor_args+=("$1")
          add_args+=("$1")
          start_args+=("$1")
        fi
        shift
        ;;
    esac
  done

  set +e
  cmd_tools --profile full
  cmd_dotfiles install

  # systutor + add + start solo si el destino es un repo git
  if git -C "$target" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    cmd_systutor "${systutor_args[@]}"
    cmd_add install "${add_args[@]}"
    cmd_start setup "${start_args[@]}"
  else
    warn "$target no es un repo git — omitiendo systutor y add"
    info "  Pasá una ruta explícita si quieres instalar sobre otro proyecto"
  fi
  set -e

  echo ""
  ok "¡Instalación completa!"
  echo ""
  info "Próximos pasos:"
  info "  1. Abrí una nueva terminal (o: source ~/.bashrc)"
  info "  2. Entrá a tu proyecto systutor"
  info "  3. Ejecutá: ./install.sh systutor"
}

# ── Help ─────────────────────────────────────────────────────────────────────
usage() {
  banner
  cat <<'EOF'
Uso: install.sh <comando> [opciones]

Comandos:
  systutor [--core|--shell] [--web-dir DIR] [RUTA]
                         Instalar systutor-core + systutor-shell
  add [install|update|list|skills] [RUTA]
                         Instalar Atomic-Driven-Development (ADD)
  start [setup|up] [--web-dir DIR] [RUTA]
                         Configurar scripts npm y arrancar servicios
  tools [--profile NAME] [--list] [--only tool...]
                         Instalar herramientas de desarrollo
  dotfiles [install|update|list]
                         Instalar/actualizar configuraciones de shell
  all [opciones]         Instalar todo (tools full + dotfiles + systutor + add)
  diag                   Diagnóstico del entorno

Opciones globales:
  --dry-run              Mostrar qué se haría sin ejecutar
  --force                No pedir confirmaciones
  --verbose              Salida detallada
  -h, --help             Mostrar esta ayuda

Perfiles (para tools):
  dev        Git, Python, Node, curl, build-essential (default)
  full       Todo incluido Docker, zellij, tmux
  minimal    Solo Git, Python, Node, curl

Ejemplos:
  ./install.sh all                          # instala todo en el directorio padre
  ./install.sh tools --profile full         # instala tools full
  ./install.sh tools --only docker git      # instala solo docker y git
  ./install.sh systutor /mi/proyecto        # monta systutor en un repo
  ./install.sh add /mi/proyecto             # clona ADD en un repo
  ./install.sh start setup                  # agrega scripts npm (frontend/services/dev)
  ./install.sh start up                     # arranca frontend + backend
  ./install.sh start up --frontend          # arranca solo frontend
  ./install.sh start up --backend           # arranca solo backend
  ./install.sh dotfiles update              # actualiza dotfiles
  ./install.sh diag                         # ver entorno actual

Variables de entorno:
  SYSTUTOR_DATABASE_URL URL de DB (default: postgresql+psycopg://postgres:postgres@localhost:5432/librefact)
  SYSTUTOR_CORE_URL     URL del repo core (default: GitHub)
  SYSTUTOR_SHELL_URL    URL del repo shell
  SYSTUTOR_DOTFILES_URL URL del repo dotfiles
  SYSTUTOR_ADD_URL      URL del repo ADD

Soportado: Linux x86_64/aarch64, macOS, Termux (Android)
EOF
}

# ── Main ─────────────────────────────────────────────────────────────────────
main() {
  # Primero parsear flags globales
  local args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --dry-run)  DRY_RUN=1; shift ;;
      --force)    FORCE=1; shift ;;
      --verbose)  VERBOSE=1; shift ;;
      -h|--help)  usage; exit 0 ;;
      --version)  echo "systutor-installer v2.0"; exit 0 ;;
      *)          args+=("$1"); shift ;;
    esac
  done

  # Si no hay argumentos, mostrar help
  if [ ${#args[@]} -eq 0 ]; then
    usage
    exit 0
  fi

  # El primer arg es el comando
  local cmd="${args[0]}"
  # Pasar el resto de args al comando
  local cmd_args=("${args[@]:1}")

  case "$cmd" in
    systutor)  cmd_systutor "${cmd_args[@]}" ;;
    add)       cmd_add "${cmd_args[@]}" ;;
    start)     cmd_start "${cmd_args[@]}" ;;
    tools)     cmd_tools "${cmd_args[@]}" ;;
    dotfiles)  cmd_dotfiles "${cmd_args[@]}" ;;
    all)       cmd_all "${cmd_args[@]}" ;;
    diag)      cmd_diag ;;
    *)         err "comando desconocido: $cmd"; echo ""; usage; exit 1 ;;
  esac
}

main "$@"
