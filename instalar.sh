#!/usr/bin/env bash
# Instalación / despliegue de HAL9000 en un solo directorio (Arch Linux).
#
# Crea todo lo que se genera o descarga dentro de ./entorno:
#   entorno/venv/      entorno Python
#   entorno/modelos/   Vosk, Piper, CAM++, RNNoise, Whisper
#   entorno/voz/       huella de voz, muestras, colas y logs del daemon
#   entorno/opencode/  configuración del agente generada con la ruta real
#
# Uso:
#   ./instalar.sh               instala (incluye paquetes del sistema con pacman)
#   ./instalar.sh --no-sistema  no toca paquetes del sistema, solo avisa
#   ./instalar.sh --ayuda       muestra esta ayuda

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENTORNO="$BASE/entorno"
VENV="$ENTORNO/venv"
MODELOS="$ENTORNO/modelos"
DATOS_VOZ="$ENTORNO/voz"
DIR_OPENCODE="$ENTORNO/opencode"
OLD="$HOME/.voz-opencode"
PY="${PYTHON:-python3}"
INSTALAR_SISTEMA=1

paso() { printf '\n== %s ==\n' "$*"; }
log()  { printf '  %s\n' "$*"; }
aviso() { printf '  AVISO: %s\n' "$*"; }
error() { printf '  ERROR: %s\n' "$*" >&2; }

while [ $# -gt 0 ]; do
    case "$1" in
        --no-sistema) INSTALAR_SISTEMA=0 ;;
        --ayuda|-h|--help)
            sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            error "opción desconocida: $1"
            exit 2
            ;;
    esac
    shift
done

sha256() {
    sha256sum "$1" | awk '{print $1}'
}

descargar() {
    # descargar URL DESTINO [SHA256 ...]
    # Se puede pasar más de un hash aceptado (por ejemplo, una copia local
    # antigua del mismo modelo con metadatos distintos).
    local url="$1" destino="$2"
    shift 2
    local tmp="${destino}.parcial"
    local actual="" esperado="" valido=0
    if [ -s "$destino" ]; then
        actual="$(sha256 "$destino")"
        if [ "$#" -eq 0 ]; then
            valido=1
        else
            for esperado in "$@"; do
                [ -n "$esperado" ] && [ "$actual" = "$esperado" ] && valido=1
            done
        fi
        if [ "$valido" = 1 ]; then
            log "ya está: $(basename "$destino")"
            return 0
        fi
        aviso "hash incorrecto en $(basename "$destino"); se descarga de nuevo"
    fi
    mkdir -p "$(dirname "$destino")"
    log "descargando $(basename "$destino") ..."
    if ! curl -fL --retry 3 --connect-timeout 20 --progress-bar -o "$tmp" "$url"; then
        rm -f "$tmp"
        error "no se pudo descargar $url"
        exit 1
    fi
    if [ "$#" -gt 0 ]; then
        actual="$(sha256 "$tmp")"
        valido=0
        for esperado in "$@"; do
            [ -n "$esperado" ] && [ "$actual" = "$esperado" ] && valido=1
        done
        if [ "$valido" != 1 ]; then
            rm -f "$tmp"
            error "hash incorrecto para $(basename "$destino")"
            error "esperado: $*"
            error "obtenido: $actual"
            exit 1
        fi
    fi
    mv -f "$tmp" "$destino"
}

paso "Comprobaciones del sistema (Arch Linux)"

if command -v pacman >/dev/null 2>&1; then
    PAQUETES=(python python-pip mpv ffmpeg pipewire-audio wireplumber grim zstd curl unzip portaudio)
    FALTAN=()
    for p in "${PAQUETES[@]}"; do
        pacman -Qq "$p" >/dev/null 2>&1 || FALTAN+=("$p")
    done
    if [ ${#FALTAN[@]} -eq 0 ]; then
        log "todos los paquetes necesarios están instalados"
    else
        log "faltan paquetes: ${FALTAN[*]}"
        if [ "$INSTALAR_SISTEMA" = 1 ]; then
            if [ "$(id -u)" -eq 0 ]; then
                SUDO=""
            elif command -v sudo >/dev/null 2>&1; then
                SUDO="sudo"
            else
                error "se necesita sudo para instalar paquetes del sistema"
                error "instálalos a mano: pacman -S --needed ${FALTAN[*]}"
                exit 1
            fi
            log "instalando con pacman ..."
            $SUDO pacman -S --needed --noconfirm "${FALTAN[@]}"
        else
            aviso "modo --no-sistema: instálalos tú con:"
            echo "    sudo pacman -S --needed ${FALTAN[*]}"
        fi
    fi
    if ! command -v google-chrome-stable >/dev/null 2>&1 \
        && ! command -v google-chrome >/dev/null 2>&1 \
        && ! command -v chromium >/dev/null 2>&1 \
        && ! command -v chromium-browser >/dev/null 2>&1 \
        && ! command -v brave-browser >/dev/null 2>&1; then
        aviso "no hay Chrome/Chromium; la ventana se abrirá en el navegador que uses"
        log "opcional: paru -S --needed google-chrome  (o sudo pacman -S chromium)"
    fi
else
    aviso "no he encontrado pacman (esta instalación está pensada para Arch Linux)"
    log "instala a mano: python python-pip mpv ffmpeg pipewire-audio wireplumber grim zstd curl unzip portaudio"
fi

command -v "$PY" >/dev/null 2>&1 || { error "falta python3"; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || { error "se necesita Python 3.10 o superior"; exit 1; }
log "$("$PY" --version)"

if pgrep -f "voz/daemon.py" >/dev/null 2>&1 || pgrep -f "\.voz-opencode/daemon.py" >/dev/null 2>&1; then
    aviso "HAL9000 está en marcha ahora mismo (puede ser la instalación antigua)"
    log "puedes seguir instalando; cuando termine, para HAL y arranca el nuevo"
    log "con ./arrancar.sh (si usabas ~/.voz-opencode, ciérralo con Ctrl+C en su terminal)"
fi

paso "Carpetas del proyecto"

mkdir -p "$ENTORNO" "$MODELOS" "$DATOS_VOZ" "$DIR_OPENCODE"
mkdir -p "$BASE/datos/hal" "$BASE/datos/musica" "$BASE/datos/tts"
log "entorno: $ENTORNO"

paso "Entorno virtual de Python"

if [ ! -x "$VENV/bin/python" ]; then
    "$PY" -m venv "$VENV"
    log "creado $VENV"
else
    log "ya existe $VENV"
fi

"$VENV/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV/bin/python" -m pip install -q -r "$BASE/requirements.txt" -r "$BASE/requirements-voz.txt"
log "dependencias de Python instaladas"

log "preparando Whisper base en entorno/modelos/whisper ..."
"$VENV/bin/python" - "$MODELOS/whisper" <<'PY'
import os
import sys
from faster_whisper import WhisperModel

destino = sys.argv[1]
os.makedirs(destino, exist_ok=True)
WhisperModel("base", device="cpu", compute_type="int8", download_root=destino)
PY
log "Whisper base listo (se reutiliza sin internet)"

paso "Lanzadores en ~/.local/bin"

mkdir -p "$HOME/.local/bin"
ln -sfn "$BASE/bin/hal_musica" "$HOME/.local/bin/hal_musica"
ln -sfn "$VENV/bin/yt-dlp" "$HOME/.local/bin/yt-dlp"
chmod +x "$BASE/bin/hal_musica" 2>/dev/null || true
log "hal_musica -> $BASE/bin/hal_musica"
log "yt-dlp     -> $VENV/bin/yt-dlp"
case ":${PATH}:" in
    *":$HOME/.local/bin:"*) ;;
    *) aviso "$HOME/.local/bin no está en tu PATH; añádelo para usar hal_musica" ;;
esac

paso "Migración desde ~/.voz-opencode (si existe)"

if [ -d "$OLD" ]; then
    log "encontrado $OLD; copiando datos que falten"
    if [ -d "$OLD/vosk-model/vosk-model-small-es-0.42" ] \
        && [ ! -d "$MODELOS/vosk-model-small-es-0.42" ]; then
        cp -a "$OLD/vosk-model/vosk-model-small-es-0.42" "$MODELOS/"
        log "Vosk"
    fi
    # Piper solo se copia si coincide con la versión fijada; si es una copia
    # antigua distinta se descarga la fijada más abajo.
    if [ -f "$OLD/voices/es_ES-sharvard-medium.onnx" ] \
        && [ ! -f "$MODELOS/es_ES-sharvard-medium.onnx" ] \
        && [ "$(sha256 "$OLD/voices/es_ES-sharvard-medium.onnx")" = \
             "234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54" ]; then
        cp -a "$OLD/voices/es_ES-sharvard-medium.onnx" "$MODELOS/"
        log "voz: es_ES-sharvard-medium.onnx"
    fi
    if [ -f "$OLD/voices/es_ES-sharvard-medium.onnx.json" ] \
        && [ ! -f "$MODELOS/es_ES-sharvard-medium.onnx.json" ] \
        && [ "$(sha256 "$OLD/voices/es_ES-sharvard-medium.onnx.json")" = \
             "c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90" ]; then
        cp -a "$OLD/voices/es_ES-sharvard-medium.onnx.json" "$MODELOS/"
        log "voz: es_ES-sharvard-medium.onnx.json"
    fi
    if [ -f "$OLD/modelos_voz/campplus.onnx" ] && [ ! -f "$MODELOS/campplus.onnx" ]; then
        cp -a "$OLD/modelos_voz/campplus.onnx" "$MODELOS/"
        log "CAM++"
    fi
    for f in huella_voz.json modo_verificacion.txt umbral_voz.txt; do
        if [ -f "$OLD/$f" ] && [ ! -f "$DATOS_VOZ/$f" ]; then
            cp -a "$OLD/$f" "$DATOS_VOZ/"
            chmod 600 "$DATOS_VOZ/$f" 2>/dev/null || true
            log "datos: $f"
        fi
    done
    if [ -d "$OLD/muestras_voz" ] && [ ! -d "$DATOS_VOZ/muestras_voz" ]; then
        cp -a "$OLD/muestras_voz" "$DATOS_VOZ/"
        chmod 700 "$DATOS_VOZ/muestras_voz" 2>/dev/null || true
        log "muestras de voz"
    fi
else
    log "no hay instalación antigua que migrar"
fi

paso "Modelos y recursos"

# RNNoise va incluido en el repositorio (296 KB).
cp -f "$BASE/voz/recursos/rnnoise_model.rnn" "$MODELOS/rnnoise_model.rnn"

if [ ! -d "$MODELOS/vosk-model-small-es-0.42" ]; then
    VOSK_ZIP="$ENTORNO/.vosk-es.zip"
    descargar \
        "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip" \
        "$VOSK_ZIP" \
        "09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f"
    log "descomprimiendo Vosk ..."
    unzip -q -o "$VOSK_ZIP" -d "$MODELOS"
    rm -f "$VOSK_ZIP"
else
    log "ya está: vosk-model-small-es-0.42"
fi

PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium"
descargar \
    "$PIPER_BASE/es_ES-sharvard-medium.onnx" \
    "$MODELOS/es_ES-sharvard-medium.onnx" \
    "234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54"
descargar \
    "$PIPER_BASE/es_ES-sharvard-medium.onnx.json" \
    "$MODELOS/es_ES-sharvard-medium.onnx.json" \
    "c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90"

descargar \
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx" \
    "$MODELOS/campplus.onnx" \
    "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25" \
    "f682b514c05d947ee3fa91cd6ec6c5c7543479a128373fa29b1faedccd21fd11"

chmod 600 "$DATOS_VOZ/huella_voz.json" 2>/dev/null || true

paso "Configuración de HAL y OpenCode"

if [ ! -s "$BASE/datos/servidor_password.txt" ]; then
    "$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))' \
        > "$BASE/datos/servidor_password.txt"
    chmod 600 "$BASE/datos/servidor_password.txt"
    log "contraseña del servidor generada"
else
    log "contraseña del servidor: ya existe"
fi

"$VENV/bin/python" - "$BASE" "$BASE/opencode_config/opencode.jsonc.in" \
    "$DIR_OPENCODE/opencode.jsonc" <<'PY'
import sys
from pathlib import Path

base = str(Path(sys.argv[1]).resolve())
plantilla = Path(sys.argv[2]).read_text(encoding="utf-8")
if "__HAL_DIR__" not in plantilla:
    raise SystemExit("la plantilla de opencode no contiene __HAL_DIR__")
destino = Path(sys.argv[3])
destino.write_text(plantilla.replace("__HAL_DIR__", base), encoding="utf-8")
PY
chmod 600 "$DIR_OPENCODE/opencode.jsonc"
log "configuración del agente generada en entorno/opencode/opencode.jsonc"

if [ -x "$HOME/.opencode/bin/opencode" ]; then
    log "OpenCode encontrado en ~/.opencode/bin/opencode"
else
    aviso "no encuentro ~/.opencode/bin/opencode"
    echo "    Instala OpenCode desde https://opencode.ai y ejecútalo una vez"
    echo "    para autenticarte con el proveedor del modelo (config.json)."
fi

paso "Listo"

echo "  Arranca con:"
echo "    cd $BASE && ./arrancar.sh"
echo
echo "  Enrolar tu voz (opcional, una vez por persona/equipo):"
echo "    cd $BASE && entorno/venv/bin/python voz/enrolar.py"
echo
echo "  Configuración del proyecto:"
echo "    código y web versionados en el repo"
echo "    entorno/ (venv, modelos, voz) ignorado por git"
