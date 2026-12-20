#!/usr/bin/env bash
# Copia completa local de HAL9000.
#
# Incluye el proyecto entero (código, entorno/ con venv y modelos, huella de
# voz, datos de ejecución) y la configuración/credenciales de OpenCode.
# NO se sube a GitHub: contiene secretos.
#
# Uso:
#   bin/copia_completa.sh              -> ~/Copias_HAL/
#   bin/copia_completa.sh /ruta/disco  -> destino alternativo (disco externo)

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PADRE="$(dirname "$BASE")"
NOMBRE="$(basename "$BASE")"
DEST="${1:-$HOME/Copias_HAL}"
TS="$(date +%Y%m%d-%H%M%S)"
ARCH="$DEST/hal_completo_$TS.tar.zst"

mkdir -p "$DEST"
chmod 700 "$DEST" 2>/dev/null || true

if [ ! -d "$BASE/entorno" ]; then
    echo "No encuentro $BASE/entorno. Ejecuta antes ./instalar.sh." >&2
    exit 1
fi

echo "Creando $ARCH ..."

cd "$PADRE"
tar --warning=no-file-changed --warning=no-file-removed \
    -cf - \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude="$NOMBRE/.git" \
    "$NOMBRE" \
    .opencode \
    .config/opencode \
    .local/share/opencode \
    .local/bin/hal_musica \
    .local/bin/yt-dlp \
  | zstd -3 -T0 -q -o "$ARCH"

echo "Calculando huella ..."
sha256sum "$ARCH" > "$ARCH.sha256"

echo
echo "Copia terminada:"
ls -lh "$ARCH"
cat "$ARCH.sha256"
echo
echo "Entradas: $(tar --zstd -tf "$ARCH" | wc -l)"
echo "Restaurar en el mismo usuario:"
echo "    tar --zstd -xf $ARCH -C \"\$HOME\""
