#!/usr/bin/env bash
# Instalación reproducible de HAL9000 en un equipo Linux.
# No sobrescribe el daemon si está en marcha.

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VOZ="$HOME/.voz-opencode"
VENV="$VOZ/venv"
BIN="$HOME/.local/bin"
PY="${PYTHON:-python3}"

paso() { printf '\n== %s ==\n' "$*"; }
log()  { printf '  %s\n' "$*"; }
aviso() { printf '  AVISO: %s\n' "$*"; }

paso "Comprobaciones"

command -v "$PY" >/dev/null || { echo "Falta python3."; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || { echo "Se necesita Python 3.10 o superior."; exit 1; }
log "$("$PY" --version)"

command -v mpv    >/dev/null || aviso "falta mpv; la música no funcionará"
command -v ffmpeg >/dev/null || aviso "falta ffmpeg; yt-dlp puede fallar"
command -v pw-play >/dev/null || aviso "falta pw-play; las ondas de voz no sonarán"

if pgrep -f "daemon.py" >/dev/null 2>&1; then
    echo "El daemon de voz está en marcha. Páralo antes de instalar:"
    echo "    kill \$(cat ~/.voz-opencode/daemon.pid)"
    exit 1
fi

paso "Carpetas"

mkdir -p "$VOZ" "$VOZ/voices" "$VOZ/modelos_voz" "$VOZ/muestras_voz"
mkdir -p "$BASE/datos/hal" "$BASE/datos/musica" "$BASE/datos/tts"
mkdir -p "$BIN"
log "$VOZ"
log "$BASE/datos"

paso "Entorno virtual"

if [ ! -x "$VENV/bin/python" ]; then
    "$PY" -m venv "$VENV"
    log "creado $VENV"
else
    log "ya existe $VENV"
fi

"$VENV/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV/bin/python" -m pip install -r "$BASE/requirements.txt" -r "$BASE/requirements-voz.txt"

paso "Módulos de voz"

for f in "$BASE"/voz/*.py "$BASE"/voz/*.md; do
    [ -e "$f" ] || continue
    install -m 644 "$f" "$VOZ/$(basename "$f")"
    log "$(basename "$f")"
done

paso "Enlaces en ~/.local/bin"

ln -sfn "$BASE/bin/hal_musica" "$BIN/hal_musica"
ln -sfn "$VENV/bin/yt-dlp"     "$BIN/yt-dlp"
chmod +x "$BASE/bin/hal_musica" 2>/dev/null || true
log "hal_musica -> $BASE/bin/hal_musica"
log "yt-dlp     -> $VENV/bin/yt-dlp"

paso "Contraseña del servidor"

if [ ! -s "$BASE/datos/servidor_password.txt" ]; then
    "$PY" -c 'import secrets; print(secrets.token_urlsafe(32))' \
        > "$BASE/datos/servidor_password.txt"
    chmod 600 "$BASE/datos/servidor_password.txt"
    log "generada"
else
    log "ya existe"
fi

paso "OpenCode"

if [ -x "$HOME/.opencode/bin/opencode" ]; then
    log "encontrado $HOME/.opencode/bin/opencode"
else
    aviso "no encuentro ~/.opencode/bin/opencode"
    echo "  Instálalo desde https://opencode.ai y revisa config.json."
fi

paso "Modelos de voz"

faltan=0
[ -d "$VOZ/vosk-model/vosk-model-small-es-0.42" ] \
    || { echo "  FALTA vosk-model-small-es-0.42 -> $VOZ/vosk-model/"; faltan=1; }
[ -f "$VOZ/voices/es_ES-sharvard-medium.onnx" ] \
    || { echo "  FALTA es_ES-sharvard-medium.onnx -> $VOZ/voices/"; faltan=1; }
[ -f "$VOZ/voices/rnnoise_model.rnn" ] \
    || { echo "  FALTA rnnoise_model.rnn -> $VOZ/voices/"; faltan=1; }
[ -f "$VOZ/modelos_voz/campplus.onnx" ] \
    || { echo "  FALTA campplus.onnx -> $VOZ/modelos_voz/"; faltan=1; }

if [ "$faltan" = 1 ]; then
    cat <<'AYUDA'

  Descargas:

    Vosk español (96 MB):
      curl -L -o /tmp/vosk-es.zip \
        https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip
      unzip -q /tmp/vosk-es.zip -d ~/.voz-opencode/vosk-model

    Voz Piper Harvard (74 MB):
      base=https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium
      curl -L -o ~/.voz-opencode/voices/es_ES-sharvard-medium.onnx      $base/es_ES-sharvard-medium.onnx
      curl -L -o ~/.voz-opencode/voices/es_ES-sharvard-medium.onnx.json $base/es_ES-sharvard-medium.onnx.json

    Campplus para biometría (27 MB):
      https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models

    rnnoise_model.rnn (296 KB):
      cópialo de la copia de seguridad completa.

AYUDA
fi

paso "Listo"

echo "  Arranca con:"
echo "    cd $BASE && $VENV/bin/python CEREBRO.py"
