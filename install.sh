#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required (Python 3.9+)." >&2
  echo "Install Python 3 first (Linux/WSL: sudo apt install python3 | macOS: brew install python3)." >&2
  exit 1
fi

python3 -c "import sys; assert sys.version_info >= (3, 9), 'Python 3.9+ required'" || {
  echo "ERROR: Python 3.9 or newer is required." >&2
  exit 1
}

exec python3 "${SCRIPT_DIR}/installer/install.py" "$@"
