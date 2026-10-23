#!/usr/bin/env bash
# Copia completa local de HAL9000.
#
# Incluye código, módulos de voz, entorno virtual, modelos, credenciales y
# datos de ejecución. NO se sube a GitHub: contiene secretos.
#
# Uso:
#   bin/copia_completa.sh              -> ~/Copias_HAL/
#   bin/copia_completa.sh /ruta/disco  -> destino alternativo (disco externo)

set -euo pipefail

DEST="${1:-$HOME/Copias_HAL}"
TS="$(date +%Y%m%d-%H%M%S)"
NAME="hal_completo_$TS"
ARCH="$DEST/$NAME.tar.zst"

mkdir -p "$DEST"
chmod 700 "$DEST" 2>/dev/null || true

if [ ! -d "$HOME/.voz-opencode" ] || [ ! -d "$HOME/1_HAL_OPENCODE" ]; then
    echo "No encuentro HAL en $HOME. Abortando." >&2
    exit 1
fi

echo "Creando $ARCH ..."

cd "$HOME"
tar --warning=no-file-changed --warning=no-file-removed \
    -cf - \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    1_HAL_OPENCODE \
    .voz-opencode \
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
