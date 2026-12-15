#!/usr/bin/env sh
# GlowUp on macOS / Linux: ./run.sh   (same options as run.bat)
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3 || command -v python)
[ -z "$PY" ] && { echo "[GlowUp] Python 3.10+ is required: https://www.python.org/downloads/"; exit 1; }
exec "$PY" run.py "$@"
