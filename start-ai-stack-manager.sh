#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

ALLOW_ROOT=0
PASS_ARGS=()
for arg in "$@"; do
  if [ "$arg" = "--force" ]; then
    ALLOW_ROOT=1
  else
    PASS_ARGS+=("$arg")
  fi
done

if [ "$(id -u)" -eq 0 ] && [ "$ALLOW_ROOT" -ne 1 ]; then
  echo ""
  echo "  Note: Please run this launcher as your normal user (NOT with sudo)."
  echo "  The manager will ask for your sudo password only on steps that need it."
  echo "  (In rootless Docker/CI containers where root is intentional, pass --force.)"
  echo ""
  exit 1
fi

if [ ! -f "$SCRIPT_DIR/ai_stack_manager.py" ]; then
  echo ""
  echo "  [ERROR] ai_stack_manager.py was not found next to this launcher."
  echo "  Please download/clone the full Install-AI-Stack repository:"
  echo "    https://github.com/weronedatabase-tech/Install-AI-Stack"
  echo ""
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1 || ! python3 -c "import sys; assert sys.version_info >= (3, 8)" >/dev/null 2>&1; then
  echo ""
  echo "  Python 3.8+ is needed to run the AI Stack Manager."
  echo "  Install it with one command for your Linux distribution:"
  echo "    • Ubuntu / Debian / Mint / Pop!_OS : sudo apt update && sudo apt install -y python3"
  echo "    • Arch / CachyOS / Manjaro         : sudo pacman -S python"
  echo "    • Fedora / RHEL / Rocky / Alma     : sudo dnf install -y python3"
  echo "    • openSUSE                         : sudo zypper install -y python3"
  echo ""
  exit 1
fi

exec python3 "$SCRIPT_DIR/ai_stack_manager.py" "${PASS_ARGS[@]}"
