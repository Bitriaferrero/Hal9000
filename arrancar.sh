#!/usr/bin/env bash
# Arranca HAL9000 con el Python del entorno virtual.
# Uso: ./arrancar.sh

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HOME/.voz-opencode/venv/bin/python"

if [ ! -x "$PY" ]; then
    echo "No encuentro el entorno virtual en $PY"
    echo "Ejecuta primero: ./instalar.sh"
    exit 1
fi

if curl -s -o /dev/null --max-time 2 http://127.0.0.1:8765/api/estado; then
    echo "HAL ya esta en marcha en http://127.0.0.1:8765"
    echo "No arranco una segunda instancia."
    exit 0
fi

cd "$BASE"
exec "$PY" CEREBRO.py "$@"
