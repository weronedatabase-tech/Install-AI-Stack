#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

if [ "$(id -u)" -eq 0 ]; then
  echo ""
  echo "  Note: Please run this launcher as your normal user (NOT with sudo)."
  echo "  The manager will ask for your sudo password only on steps that need it."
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

exec python3 "$SCRIPT_DIR/ai_stack_manager.py" "$@"
