#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo ""
echo "============================================================================"
echo "  Local AI Coding Stack Manager — Easy macOS Launcher"
echo "============================================================================"
echo ""

if ! command -v python3 >/dev/null 2>&1 || ! python3 -c "import sys; assert sys.version_info >= (3, 8)" >/dev/null 2>&1; then
  echo "  Python 3.8+ is needed to run the AI Stack Manager."
  echo ""
  if command -v brew >/dev/null 2>&1; then
    read -r -p "  Install Python 3 automatically using Homebrew? [Y/n]: " ans
    ans="${ans:-Y}"
    if [[ "$ans" =~ ^[Yy]$ ]]; then
      brew install python
    else
      echo "  Install Python 3 from https://www.python.org/downloads/ or run: brew install python"
      read -r -p "  Press Enter to close..."
      exit 1
    fi
  else
    echo "  macOS can install Python 3 via Apple's Command Line Tools or Python.org:"
    echo "    • Option A (easiest): Download from https://www.python.org/downloads/"
    echo "    • Option B (terminal): Run  xcode-select --install"
    echo ""
    read -r -p "  Press Enter to close..."
    exit 1
  fi
fi

if [ ! -f "$SCRIPT_DIR/ai_stack_manager.py" ]; then
  echo "  [ERROR] ai_stack_manager.py was not found next to this launcher."
  echo "  Please download and unzip the full Install-AI-Stack folder from GitHub:"
  echo "    https://github.com/weronedatabase-tech/Install-AI-Stack"
  echo ""
  read -r -p "  Press Enter to close..."
  exit 1
fi

python3 "$SCRIPT_DIR/ai_stack_manager.py" "$@"
rc=$?
if [ "$rc" -ne 0 ]; then
  echo ""
  read -r -p "  Exited with code $rc. Press Enter to close..."
fi
exit "$rc"
