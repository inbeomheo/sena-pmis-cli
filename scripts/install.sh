#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: Python not found: $PYTHON_BIN" >&2
  exit 1
fi

if ! command -v google-chrome >/dev/null 2>&1 && ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1; then
  echo "WARN: Chrome/Chromium not found. browser-inout needs google-chrome or --chrome PATH." >&2
fi

"$PYTHON_BIN" -m pip install -e "$ROOT"

echo "Installed sena-pmis-cli. Try:"
echo "  pmis sites"
echo "  pmis browser-inout --site green --date today --xlsx"
echo "  pmis browser-inout --site cho --from 2026-05-11 --to 2026-05-14 --xlsx"
