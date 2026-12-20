#!/usr/bin/env python3
"""Daemon de voz para opencode.

Escucha el micrófono buscando la palabra de activación (HAL). Al oírla,
graba la instrucción, la transcribe con Whisper y la escribe en la cola
para que el plugin la inyecte en opencode. También lee el archivo
"para_hablar.txt" y lo dice en voz alta (piper).

Detección de wake (diseño vigente, validado en el entorno real):
  - Disparo por ENERGÍA: umbral adaptativo sobre el suelo de ruido en vivo
    (percentil 30 del RMS de los últimos ~30 s). Nuestra voz al decir HAL
    da un RMS mucho mayor que el fondo (TV/música ~0.02-0.19); margen claro.
  - Validación con Whisper: se transcribe el trozo capturado (RNNoise limpio)
    y SOLO se acepta si la primera palabra es corta (1-3 letras: "al", "hal",
    "jal", "hola", "ola"...). Regla innegociable: sin esa palabra inicial
    corta no hay transcripción ni comando.
  - El flag 'hablando' bloquea la detección mientras el daemon se reproduce
    a sí mismo, para no auto-dispararse (eco) ni capturar su propia voz.

Uso: python daemon.py [--debug]
"""
import argparse
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import wave

DIR = os.path.dirname(os.path.abspath(__file__))
if DIR not in sys.path:
    sys.path.insert(0, DIR)
from rutas import DATOS, MODELOS, VENV  # noqa: E402
from voz_biometria import (VerificadorVoz, leer_modo, escribir_modo,  # noqa: E402
                           leer_umbral)

BASE = str(DATOS)
PIPER_BIN = str(VENV / "bin/piper")
PIPER_MODEL = str(MODELOS / "es_ES-sharvard-medium.onnx")
PIPER_CONFIG = str(MODELOS / "es_ES-sharvard-medium.onnx.json")
PIPER_SPEAKER = "1"  # es_ES-sharvard-medium: 0 = M, 1 = F
RNNOISE_MODEL = str(MODELOS / "rnnoise_model.rnn")
WHISPER_DIR = str(MODELOS / "whisper")
QUEUE_FILE = os.path.join(BASE, "comandos.jsonl")
SAY_FILE = os.path.join(BASE, "para_hablar.txt")
ESTADO_FILE = os.path.join(BASE, "estado.txt")
PID_FILE = os.path.join(BASE, "daemon.pid")
LISTA_HOME = os.path.join(BASE, "lista_home.txt")
MAX_NOMBRES_HOME = 8
YTDLP = str(VENV / "bin/yt-dlp")
MUSICA_PID = os.path.join(BASE, "musica.pid")

RATE = 16000
CHUNK = 4000
MAX_AUDIO_S = 25
MIN_AUDIO_MS = 300
PRE_CHUNKS = 10       # ~2.5 s de audio previo al disparo (coge el "HAL"
                      # aunque el disparo de energía llegue con la orden)
SILENCE_CHUNKS = 3    # ~0.75 s de silencio para dar por terminada la orden

# ---------------- Energía (medido en vivo) ----------------
# Calibración: tu voz al decir HAL da RMS ~0.04-0.10; el fondo/silencio
# ~0.007-0.014; TV/música ~0.02-0.19.
# Umbral = suelo_de_ruido * FACTOR, con mínimo ENERGY_MIN y tope
# ENERGY_MAX (no exigir más que tu voz normal).
ENERGY_FACTOR = 2.5
ENERGY_MIN = 0.05
ENERGY_MAX = 0.2

# Variantes que Whisper suele devolver al decir "HAL". Antes se aceptaba
# cualquier palabra de 1-3 letras, lo que disparaba el daemon con ruido.
WAKE_WORDS = {"hal", "al", "jal", "khal", "hala", "hola", "ola", "all", "hall"}
# Variantes que se aceptan en cualquier posición de las 3 primeras palabras
# (Whisper a veces antepone una muletilla: "Sofía, HAL, dime la fecha").
WAKE_FUERTES = {"hal", "jal", "khal", "hall"}
FLOOR_PERCENTILE = 30
FLOOR_WINDOW = 120   # chunks de historial para estimar el suelo (~30s)


def log(*args):
    print("[daemon]", *args, flush=True)


hablando = False  # True mientras el daemon se está reproduciendo a sí mismo


def set_estado(estado):
    try:
        with open(ESTADO_FILE, "w") as f:
            f.write(estado)
    except Exception:
        pass


def limpiar_ruido(audio):
    """Limpia el audio del ruido de fondo (TV, música, otras voces) con
    RNNoise (ffmpeg arnndn). Devuelve float32 mono limpio, o el audio de
    entrada si falla."""
    import numpy as np
    try:
        p = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if p > 0.0:
            audio = audio / p * 0.9
        tmp_in = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp_out = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp_in.close(); tmp_out.close()
        w = wave.open(tmp_in.name, "wb")
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((audio * 32767).astype(np.int16).tobytes())
        w.close()
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error",
             "-i", tmp_in.name,
             "-af", "arnndn=model=%s" % RNNOISE_MODEL,
             "-ar", str(RATE), "-ac", "1", "-y", tmp_out.name],
            check=True, timeout=30)
        with wave.open(tmp_out.name, "rb") as w2:
            n = w2.getnframes()
            raw = w2.readframes(n)
        limpio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32767.0
        os.unlink(tmp_in.name); os.unlink(tmp_out.name)
        return limpio
    except Exception as e:
        log("arnndn falló, uso audio crudo:", e)
        return audio


def transcribir(audio, whisper_model):
    segments, _info = whisper_model.transcribe(audio, language="es", beam_size=5)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return text


def contiene_wake(text):
    """¿El texto empieza con la wake word? Solo se aceptan variantes de HAL;
    así no se dispara con cualquier frase que empiece por una palabra corta.
    También tolera que Whisper pegue "Al" con el verbo: "Alpón", "Aldime"..."""
    import string
    import unicodedata
    t = text.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    t = "".join(c for c in unicodedata.normalize("NFD", t)
                if unicodedata.category(c) != "Mn")
    palabras = t.split()
    if not palabras:
        return False
    primera = palabras[0]
    # 1) Wake explícita en las 3 primeras palabras. "hola"/"ola"/"al" solo
    #    al principio o en frases muy cortas: son demasiado comunes.
    for i, palabra in enumerate(palabras[:3]):
        if palabra not in WAKE_WORDS:
            continue
        if i == 0 or palabra in WAKE_FUERTES:
            return True
        if len(palabras) <= 2:
            return True
        if i + 1 < len(palabras) and palabras[i + 1].startswith(VERBOS_COMANDO):
            return True
    # Whisper a veces transcribe HAL como "han"/"ham". Se acepta solo si
    # la siguiente palabra es claramente un verbo de comando.
    if primera in ("han", "ham", "an") and len(palabras) > 1:
        if palabras[1].startswith(("pon", "abre", "busca", "dime", "di",
                                    "que", "muestra", "lista", "para",
                                    "reproduce", "quita", "calla")):
            return True
    for wake in WAKE_WORDS:
        if primera.startswith(wake):
            resto = primera[len(wake):]
            if resto.startswith(("dime", "di", "que", "cuentame", "dame",
                                 "pon", "ponme", "reproduce", "abre", "busca",
                                 "muestra", "muestrame", "lista", "para",
                                 "deten", "quita", "calla")):
                return True
    return False


# Palabras que Whisper suele devolver cuando solo se dice la wake word.
# "Hola, Juan" / "Hola, Chan" son en realidad un "HAL" mal transcrito.
WAKE_SOLA = {"hola", "hal", "al", "jal", "khal", "hala", "ola", "all",
             "hall", "hey", "oye", "juan", "chan", "san"}


VERBOS_COMANDO = ("pon", "abre", "busca", "dime", "di", "que", "muestra",
                  "lista", "para", "deten", "reproduce", "quita", "calla",
                  "cuenta", "dame", "ensena", "ensenia")


def es_solo_wake(texto):
    """¿La transcripción es SOLO la palabra de activación, sin orden detrás?
    Sirve para abrir una ventana de escucha tras 'HAL' en vez de mandar un
    comando vacío al modelo. Tolera muletillas ("Sofía, HAL")."""
    t = _texto_normalizado(texto)
    palabras = t.split()
    if not palabras or not contiene_wake(t):
        return False
    if len(palabras) > 5:
        return False
    for p in palabras:
        if p.startswith(VERBOS_COMANDO):
            return False
    return True


BEEP_FILE = os.path.join(BASE, "beep.wav")


def preparar_beep():
    """Genera el pitido de 'te escucho' la primera vez."""
    if os.path.exists(BEEP_FILE):
        return
    try:
        freq, dur, rate = 880.0, 0.12, RATE
        n = int(rate * dur)
        fade = max(1, int(rate * 0.01))
        frames = bytearray()
        for i in range(n):
            env = min(1.0, i / fade, (n - i) / fade)
            v = int(0.25 * env * 32767 * math.sin(2 * math.pi * freq * i / rate))
            frames += struct.pack("<h", max(-32768, min(32767, v)))
        with wave.open(BEEP_FILE, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        log("beep generado:", BEEP_FILE)
    except Exception as e:
        log("beep error:", e)


def beep():
    """Pitido corto de confirmación (no bloquea el micrófono)."""
    try:
        subprocess.Popen(["pw-play", BEEP_FILE], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception as e:
        log("beep play error:", e)


def deberia_hablar(texto):
    """TTS por defecto: si el usuario ha hablado, la respuesta se dice en voz
    alta. Solo se queda en texto cuando la orden es de acción o de listados,
    donde leerla en alto sería incómodo e inútil.
    """
    t = texto.lower().strip()
    no_hablar_words = ("lista", "listar", "muéstrame", "muestrame",
                       "muestra", "mostrar", "muestra los", "crea un",
                       "hazme un", "archivo", "creame", "cómo instalo",
                       "instala", "script", "comando", "código", "codigo")
    return not any(w in t for w in no_hablar_words)



def speak(text):
    text = text.replace("#", "").replace("*", "").replace("`", " ").strip()
    if not text:
        return
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav = tf.name
        log("speak: modelo=%s speaker=%s" % (os.path.basename(PIPER_MODEL), PIPER_SPEAKER))
        p = subprocess.Popen([PIPER_BIN, "-m", PIPER_MODEL, "-c", PIPER_CONFIG,
                              "-s", PIPER_SPEAKER, "-f", wav],
                             stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.communicate(input=text.encode("utf-8"))
        if p.returncode == 0:
            subprocess.Popen(["pw-play", wav], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        else:
            log("speak: piper falló con código %s" % p.returncode)
    except Exception as e:
        log("speak error:", e)


def already_running():
    try:
        with open(PID_FILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        # El PID puede haberse reciclado y pertenecer a otro proceso: solo
        # cuenta como daemon vivo si su línea de comandos es la nuestra.
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
            return "daemon.py" in cmd
        except OSError:
            return True
    except (OSError, ValueError, FileNotFoundError):
        return False


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
         "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_en_voz():
    """Fecha de hoy en prosa hablable: 'Hoy es martes, uno de septiembre de dos mil veintiséis'."""
    import datetime
    hoy = datetime.datetime.now()
    d = hoy.day
    dia_txt = ("uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho",
               "nueve", "diez", "once", "doce", "trece", "catorce", "quince",
               "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte")[d - 1] if d <= 20 else str(d)
    año_txt = {2026: "dos mil veintiséis"}.get(hoy.year, str(hoy.year))
    return ("Hoy es %s, %s de %s de %s." % (DIAS[hoy.weekday()], dia_txt,
                                            MESES[hoy.month - 1], año_txt))


UNIDADES_ES = ("cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete",
               "ocho", "nueve", "diez", "once", "doce", "trece", "catorce",
               "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve",
               "veinte")
VEINTI_ES = {21: "veintiuno", 22: "veintidós", 23: "veintitrés",
             24: "veinticuatro", 25: "veinticinco", 26: "veintiséis",
             27: "veintisiete", 28: "veintiocho", 29: "veintinueve"}
DECENAS_ES = {30: "treinta", 40: "cuarenta", 50: "cincuenta"}


def numero_es(n):
    if 0 <= n <= 20:
        return UNIDADES_ES[n]
    if n in VEINTI_ES:
        return VEINTI_ES[n]
    if 30 <= n <= 59:
        dec, uni = divmod(n, 10)
        base = DECENAS_ES[dec * 10]
        return base if uni == 0 else base + " y " + UNIDADES_ES[uni]
    return str(n)


def hora_en_voz():
    """Hora actual en prosa hablable: 'Son las cinco y cinco de la tarde.'"""
    import datetime
    ahora = datetime.datetime.now()
    h, m = ahora.hour, ahora.minute
    h12 = h % 12 or 12
    if 6 <= h < 12:
        sufijo = "de la mañana"
    elif 12 <= h < 20:
        sufijo = "de la tarde"
    elif 20 <= h < 24:
        sufijo = "de la noche"
    else:
        sufijo = "de la madrugada"
    inicio = "Es la una" if h12 == 1 else "Son las " + numero_es(h12)
    if m == 0:
        return inicio + " en punto " + sufijo + "."
    if m == 15:
        return inicio + " y cuarto " + sufijo + "."
    if m == 30:
        return inicio + " y media " + sufijo + "."
    if m == 45:
        return inicio + " y tres cuartos " + sufijo + "."
    if m < 30:
        return inicio + " y " + numero_es(m) + " " + sufijo + "."
    restante = 60 - m
    if restante == 15:
        return inicio + " menos cuarto " + sufijo + "."
    return inicio + " menos " + numero_es(restante) + " " + sufijo + "."


def pedir_hora(texto):
    """¿El texto pide la hora? Evita confundirlo con 'ahora' y tolera
    transcripciones habituales de Whisper ('oda', 'ora', 'oráis', 'curais')."""
    import string
    t = texto.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    palabras = t.split()
    if "hora" in palabras or "horas" in palabras:
        return True
    variantes = {"oda", "hoda", "ora", "oráis", "orais", "curais", "curaes"}
    if any(w in palabras for w in variantes):
        return any(w in palabras for w in ("dime", "di", "que", "qué", "han", "ham"))
    return False


def pedir_hora_sin_wake(texto):
    """Detecta preguntas de hora aunque Whisper haya perdido el HAL."""
    import string
    t = texto.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    palabras = t.split()
    if not pedir_hora(texto):
        return False
    return any(w in palabras for w in ("hal", "al", "han", "ham", "dime",
                                        "di", "que", "qué", "curais"))


def pedir_home(texto):
    """¿El texto pide ver el contenido de la carpeta personal?"""
    import string
    t = texto.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    palabras = t.split()
    if "home" in palabras:
        return True
    if "carpeta" in palabras and ("personal" in palabras or "usuario" in palabras):
        return True
    if "directorio" in palabras and ("personal" in palabras or "usuario" in palabras):
        return True
    if "contenido" in palabras and ("carpeta" in palabras or "home" in palabras):
        return True
    return False


def _nombre_para_voz(nombre):
    """Suaviza nombres de archivo para que Piper los pronuncie mejor."""
    return (nombre.replace("_", " ").replace("-", " ")
            .replace(".", " ").replace("  ", " ").strip())


def listar_home_en_voz():
    """Resumen hablado del home y lista completa en lista_home.txt."""
    home = os.path.expanduser("~")
    carpetas, ficheros = [], []
    with os.scandir(home) as entradas:
        for entrada in entradas:
            if entrada.name.startswith("."):
                continue
            if entrada.is_dir():
                carpetas.append(entrada.name)
            else:
                ficheros.append(entrada.name)
    carpetas.sort(key=str.lower)
    ficheros.sort(key=str.lower)

    with open(LISTA_HOME, "w", encoding="utf-8") as f:
        f.write("Carpeta personal: %s\n\n" % home)
        f.write("Carpetas (%d):\n" % len(carpetas))
        for nombre in carpetas:
            f.write("  %s/\n" % nombre)
        f.write("\nFicheros (%d):\n" % len(ficheros))
        for nombre in ficheros:
            f.write("  %s\n" % nombre)

    partes = ["Tu carpeta personal es %s." % home,
              "Hay %d carpetas y %d ficheros visibles." % (len(carpetas), len(ficheros))]
    if carpetas:
        muestra = ", ".join(_nombre_para_voz(n) for n in carpetas[:MAX_NOMBRES_HOME])
        resto = len(carpetas) - MAX_NOMBRES_HOME
        partes.append("Carpetas: %s%s" % (muestra, (" y %d más." % resto) if resto > 0 else "."))
    if ficheros:
        muestra = ", ".join(_nombre_para_voz(n) for n in ficheros[:MAX_NOMBRES_HOME])
        resto = len(ficheros) - MAX_NOMBRES_HOME
        partes.append("Ficheros: %s%s" % (muestra, (" y %d más." % resto) if resto > 0 else "."))
    partes.append("La lista completa está en el archivo lista home, dentro de la carpeta voz opencode.")
    return " ".join(partes)


def pedir_fecha(texto):
    """¿El texto pide la fecha (o el día)? Devuelve True si es un comando de fecha."""
    t = texto.lower().strip()
    return ("fecha" in t or "fecha de hoy" in t or "qué día" in t or "que dia" in t)


def _texto_normalizado(texto):
    import string
    import unicodedata
    t = texto.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    t = "".join(c for c in unicodedata.normalize("NFD", t)
                if unicodedata.category(c) != "Mn")
    return t.strip()


def _limpiar_consulta(consulta):
    consulta = consulta.strip(" .,!?¿¡\"'")
    consulta = re.sub(r"\b(?:en|de)\s+youtube\b", "", consulta, flags=re.I)
    consulta = re.sub(r"\bpor favor\b", "", consulta, flags=re.I)
    consulta = re.sub(r"\s+", " ", consulta)
    return consulta.strip()


def pedir_youtube(texto):
    t = _texto_normalizado(texto)
    palabras = t.split()
    return ("youtube" in t or "yutub" in t or "yutu" in t
            or ("you" in palabras and "tube" in palabras))


def consulta_youtube(texto):
    t = texto.strip().rstrip(" .!?¿¡")
    m = re.search(r"\b(?:busca|buscar|búscame|buscame)\b\s+(.+)", t, re.I)
    if m:
        return _limpiar_consulta(m.group(1))
    m = re.search(r"\b(?:youtube|yutub|yutu)\b\s*(?:y\s*)?(?:busca\s*)?(.+)", t, re.I)
    if m:
        return _limpiar_consulta(m.group(1))
    return ""


def abrir_youtube(consulta):
    import urllib.parse
    if consulta:
        url = ("https://www.youtube.com/results?search_query="
               + urllib.parse.quote_plus(consulta))
    else:
        url = "https://www.youtube.com/"
    try:
        subprocess.Popen(["firefox", url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        log("YouTube abierto:", url)
        return True
    except Exception as e:
        log("abrir YouTube error:", e)
        return False


def pedir_musica(texto):
    t = _texto_normalizado(texto)
    palabras = t.split()
    if any(w in palabras for w in ("pon", "ponme", "reproduce", "reproduceme")):
        return consulta_musica(texto) is not None
    if ("musica" in palabras or "música" in palabras) and not any(
            w in palabras for w in ("busca", "buscar", "búscame", "buscame")):
        return consulta_musica(texto) is not None
    return False


def pedir_musica_sin_wake(texto):
    """Poner música sin wake ("Val, pon música de X"): se exige que la frase
    mencione música para no confundir la TV con una orden."""
    return "musica" in _texto_normalizado(texto) and pedir_musica(texto)


def consulta_musica(texto):
    t = texto.strip().rstrip(" .!?¿¡")
    patrones = (
        r"\b(?:pon|ponme|reproduce|reproduceme)\s+(?:música|musica)\s+(?:de\s+)?(.+)",
        r"\b(?:pon|ponme|reproduce|reproduceme)\s+(.+)",
        r"\b(?:música|musica)\s+de\s+(.+)",
    )
    for patron in patrones:
        m = re.search(patron, t, re.I)
        if m:
            consulta = _limpiar_consulta(m.group(1))
            consulta = re.sub(r"^(?:algo\s+de|un\s+poco\s+de)\s+", "",
                              consulta, flags=re.I).strip()
            if consulta.lower() not in ("", "musica", "música", "la musica", "la música"):
                return consulta
    return None


def pedir_parar_musica(texto):
    t = _texto_normalizado(texto)
    palabras = t.split()
    if not any(w in palabras for w in ("musica", "música")):
        return False
    return any(w in palabras for w in ("para", "parar", "parala", "pera",
                                        "deten", "detener", "quita", "quitar",
                                        "calla", "callar", "apaga", "apagar",
                                        "stop"))


def musica_sonando():
    try:
        with open(MUSICA_PID) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, FileNotFoundError):
        return False


def parar_musica():
    if not os.path.exists(MUSICA_PID):
        return False
    try:
        with open(MUSICA_PID) as f:
            pid = int(f.read().strip())
        try:
            os.killpg(os.getpgid(pid), 15)
        except OSError:
            try:
                os.kill(pid, 15)
            except OSError:
                pass
    except (OSError, ValueError, FileNotFoundError):
        pass
    try:
        os.remove(MUSICA_PID)
    except FileNotFoundError:
        pass
    return True


def reproducir_musica(consulta):
    parar_musica()
    set_estado("processing")
    try:
        res = subprocess.run(
            [YTDLP, "--no-warnings", "--no-playlist", "-f", "bestaudio",
             "-g", "ytsearch1:" + consulta],
            capture_output=True, text=True, timeout=75)
    except Exception as e:
        log("yt-dlp error:", e)
        return False
    urls = [line.strip() for line in res.stdout.splitlines()
            if line.strip().startswith("http")]
    if res.returncode != 0 or not urls:
        log("yt-dlp sin URL:", (res.stderr or "")[-400:])
        return False
    try:
        p = subprocess.Popen(
            ["mpv", "--no-video", "--really-quiet", "--volume=65", urls[0]],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
    except Exception as e:
        log("mpv error:", e)
        return False
    with open(MUSICA_PID, "w") as f:
        f.write(str(p.pid))
    time.sleep(1.0)
    if p.poll() is not None:
        log("mpv terminó inmediatamente")
        try:
            os.remove(MUSICA_PID)
        except FileNotFoundError:
            pass
        return False
    log("Reproduciendo:", consulta, "pid=", p.pid)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    os.makedirs(BASE, exist_ok=True)

    if already_running():
        log("Ya hay otro daemon corriendo. Saliendo.")
        sys.exit(0)

    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    import numpy as np
    import sounddevice as sd
    from faster_whisper import WhisperModel

    os.makedirs(WHISPER_DIR, exist_ok=True)
    whisper = WhisperModel("base", device="cpu", compute_type="int8",
                           download_root=WHISPER_DIR)
    verificador = VerificadorVoz()
    if verificador.disponible:
        log("Biometría lista: modo=%s perfil=%s" %
            (leer_modo(), "sí" if verificador.tiene_perfil else "no"))
    else:
        log("Biometría no disponible (%s); sigo sin verificación."
            % verificador.error)

    def verificar_voz(audio, etiqueta="orden"):
        """Comprueba que el audio es del usuario enrolado.

        Devuelve "si" (claro), "duda" (parecido: el daemon exigirá la wake
        explícita) o "no" (se descarta sin gastar Whisper).
        """
        permitir, sim, motivo = verificador.comprobar(audio)
        if motivo in ("aceptado", "rechazado", "registrar", "duda"):
            log("Biometría (%s): %s sim=%.3f umbral=%.2f"
                % (etiqueta, motivo, sim, leer_umbral()))
        elif motivo != "off":
            log("Biometría (%s): %s (se deja pasar)" % (etiqueta, motivo))
        if not permitir:
            try:
                with open("/tmp/opencode/rechazado.wav", "wb") as _f:
                    w = wave.open(_f, "wb")
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
                    w.writeframes((audio * 32767).astype("int16").tobytes())
                    w.close()
            except Exception:
                pass
            return "no"
        return "duda" if motivo == "duda" else "si"
    preparar_beep()
    log("Modelos listos. Escuchando... di HAL")

    import threading

    def speak_loop():
        while True:
            try:
                say = open(SAY_FILE).read().strip()
                if say:
                    open(SAY_FILE, "w").close()
                    speak(say)
                    # Bloquear el wake mientras suena el audio (y margen de eco)
                    # para no auto-escucharse. 3s + aprox. 0.08s por carácter.
                    global hablando
                    hablando = True
                    espera = 3 + 0.08 * len(say)
                    time.sleep(min(espera, 120))
                    hablando = False
            except FileNotFoundError:
                pass
            except Exception as e:
                hablando = False
                log("speak_loop error:", e)
            time.sleep(0.6)

    threading.Thread(target=speak_loop, daemon=True).start()

    def capturar_seguimiento(timeout_s=10.0):
        """Tras un 'HAL' a secas: espera la orden sin exigir la wake otra vez.
        Devuelve el audio ya recortado, o None si no llega nada a tiempo."""
        inicio = time.time()
        try:
            with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                blocksize=CHUNK) as stream:
                pre = []
                while True:
                    if time.time() - inicio > timeout_s:
                        return None
                    data, _ = stream.read(CHUNK)
                    x = np.clip(data[:, 0], -1, 1)
                    if hablando:
                        pre = []
                        continue
                    rms = float(np.sqrt(np.mean(x ** 2)))
                    pre.append(x)
                    pre = pre[-PRE_CHUNKS:]
                    if rms > ENERGY_MIN:
                        if args.debug:
                            log("seguimiento: voz rms=%.3f" % rms)
                        break
                captura = list(pre)
                max_chunks = int(MAX_AUDIO_S * RATE / CHUNK)
                ultima_voz = len(captura)
                while len(captura) < max_chunks:
                    data, _ = stream.read(CHUNK)
                    if hablando:
                        return None
                    x = np.clip(data[:, 0], -1, 1)
                    captura.append(x)
                    rms = float(np.sqrt(np.mean(x ** 2)))
                    if rms > ENERGY_MIN:
                        ultima_voz = len(captura)
                    elif len(captura) - ultima_voz >= SILENCE_CHUNKS:
                        break
        except Exception as e:
            log("seguimiento error:", e)
            return None
        if len(captura) < int(MIN_AUDIO_MS / 1000 * RATE / CHUNK):
            return None
        audio = np.concatenate(captura)
        try:
            amp = np.abs(audio)
            voz = amp > 0.02
            if voz.any():
                idx = np.where(voz)[0]
                audio = audio[max(0, int(idx[0]) - int(RATE * 0.1)):
                              min(len(audio), int(idx[-1]) + int(RATE * 0.3))]
        except Exception:
            pass
        return audio

    while True:
        try:
            set_estado("listening")
            exigir_wake = False
            piso_hist = []
            umbral = ENERGY_MIN
            with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                blocksize=CHUNK) as stream:
                # FASE 1: esperar voz por encima del suelo de ruido (wake).
                pre = []  # ring buffer ~1.5s previo al disparo
                while True:
                    data, _ = stream.read(CHUNK)
                    x = np.clip(data[:, 0], -1, 1)
                    if hablando:
                        pre = []
                        continue
                    rms = float(np.sqrt(np.mean(x ** 2)))
                    piso_hist.append(rms)
                    piso_hist = piso_hist[-FLOOR_WINDOW:]
                    piso = float(np.percentile(piso_hist, FLOOR_PERCENTILE))
                    umbral = min(ENERGY_MAX, max(ENERGY_MIN, piso * ENERGY_FACTOR))
                    pre.append(x)
                    pre = pre[-PRE_CHUNKS:]
                    if rms > umbral:
                        if args.debug:
                            log("Voz detectada: rms=%.3f piso=%.3f umbral=%.3f"
                                % (rms, piso, umbral))
                        break

                # FASE 2: capturar la orden (voz + silencio final).
                captura = list(pre)
                max_chunks = int(MAX_AUDIO_S * RATE / CHUNK)
                ultima_voz = len(captura)
                while len(captura) < max_chunks:
                    data, _ = stream.read(CHUNK)
                    if hablando:
                        captura = []
                        break
                    x = np.clip(data[:, 0], -1, 1)
                    captura.append(x)
                    rms = float(np.sqrt(np.mean(x ** 2)))
                    if rms > umbral:
                        ultima_voz = len(captura)
                    elif len(captura) - ultima_voz >= SILENCE_CHUNKS:
                        break

            set_estado("recording")
            if len(captura) < int(MIN_AUDIO_MS / 1000 * RATE / CHUNK):
                log("Captura demasiado corta, sigo escuchando.")
                continue
            audio = np.concatenate(captura)

            # Recortar a la ORDEN (el tramo de voz tras el disparo). El pre-roll
            # (~1.5s del "HAL") y el silencio final degradan la transcripción de
            # whisper: recortamos al primer y último pico de voz real.
            try:
                amp = np.abs(audio)
                voz = amp > 0.02
                if voz.any():
                    idx = np.where(voz)[0]
                    audio = audio[max(0, int(idx[0]) - int(RATE * 0.1)):
                                  min(len(audio), int(idx[-1]) + int(RATE * 0.3))]
            except Exception:
                pass
            log("Captura de instrucción (%.2fs)" % (len(audio) / RATE))

            # ¿Es la voz del usuario? Si no, se descarta ANTES de Whisper:
            # la TV y otras personas no llegan a costar una transcripción.
            set_estado("verificando")
            voz_estado = verificar_voz(audio, "orden")
            if voz_estado == "no":
                log("Descartado: la voz no coincide con el usuario.")
                time.sleep(1.2)
                continue
            exigir_wake = (voz_estado == "duda")

            set_estado("processing")
            peak = float(np.max(np.abs(audio))) if len(audio) else 0
            if peak > 1.0:
                audio = audio / peak * 0.9
            try:
                with open("/tmp/opencode/ultima_grab.wav", "wb") as _f:
                    w = wave.open(_f, "wb")
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
                    w.writeframes((audio * 32767).astype("int16").tobytes())
                    w.close()
                log("debug: grabada ultima_grab.wav peak=%.3f len=%d"
                    % (peak, len(audio)))
            except Exception as e:
                log("debug dump error:", e)

            limpio = limpiar_ruido(audio)
            text = transcribir(limpio, whisper)
            if not text:
                log("Transcripción vacía (descartado).")
                continue
            log("Transcripción:", text)

            # Voz en zona de duda: se ha dejado pasar a Whisper, pero solo se
            # ejecuta si la wake word está claramente presente.
            if exigir_wake and not contiene_wake(text):
                log("Descartado: voz dudosa sin wake explícita: %r" % text)
                continue

            # Si se entiende una pregunta de hora aunque el wake se haya
            # perdido ("Han curais" = "HAL, ¿qué hora es?"), responder.
            if not contiene_wake(text) and pedir_hora_sin_wake(text):
                try:
                    with open(SAY_FILE, "w") as f:
                        f.write(hora_en_voz())
                except Exception as e:
                    log("escribir hora error:", e)
                log("Hora respondida por voz (sin wake).")
                continue

            # Fecha sin wake: "dime la fecha" es inequívoca. Con la voz ya
            # verificada, no hace falta que Whisper acierte con el HAL.
            if not contiene_wake(text) and pedir_fecha(text):
                try:
                    with open(SAY_FILE, "w") as f:
                        f.write(fecha_en_voz())
                except Exception as e:
                    log("escribir fecha error:", e)
                log("Fecha respondida por voz (sin wake).")
                continue

            # Whisper a veces convierte "HAL" en "Val", "Gal" o "Jan" y la
            # orden de música se queda sin wake. "para la música" / "pon
            # música" son inequívocas, así que se aceptan igualmente.
            if not contiene_wake(text) and (pedir_parar_musica(text)
                                            or pedir_musica_sin_wake(text)):
                log("Música sin wake: %r" % text)
            elif not contiene_wake(text):
                log("Descartado: sin palabra de activación: %r" % text)
                try:
                    with open("/tmp/opencode/descartado.wav", "wb") as _f:
                        w = wave.open(_f, "wb")
                        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
                        w.writeframes((audio * 32767).astype("int16").tobytes())
                        w.close()
                except Exception:
                    pass
                continue
            log("WAKE VALIDADO: %r" % text)

            # Wake sola ("HAL", "hola HAL"): acusar con un pitido y abrir una
            # ventana corta para la orden, sin exigir la wake otra vez.
            if es_solo_wake(text):
                beep()
                # Dejar que el pitido termine antes de abrir el micro: si no,
                # el propio beep supera el umbral y se graba como "orden".
                time.sleep(0.25)
                set_estado("recording")
                log("Solo wake: escuchando la orden...")
                audio2 = capturar_seguimiento()
                text2 = ""
                if audio2 is not None:
                    estado2 = verificar_voz(audio2, "seguimiento")
                    if estado2 == "no":
                        log("Descartado: la orden de seguimiento no es del usuario.")
                        time.sleep(1.2)
                        continue
                if audio2 is not None:
                    text2 = transcribir(limpiar_ruido(audio2), whisper)
                if not text2:
                    with open(SAY_FILE, "w") as f:
                        f.write("No te he oído. Di HAL otra vez.")
                    log("Solo wake sin orden: no se oyó nada.")
                    continue
                log("Orden de seguimiento:", text2)
                if es_solo_wake(text2):
                    continue
                text = text2

            # Comando ESPECIAL del home: ruta, carpetas y ficheros por voz.
            if pedir_home(text):
                try:
                    with open(SAY_FILE, "w", encoding="utf-8") as f:
                        f.write(listar_home_en_voz())
                except Exception as e:
                    log("escribir home error:", e)
                log("Home respondido por voz.")
                continue

            # Comando ESPECIAL de hora: responder directamente por voz sin
            # pasar por el modelo ni por el chat (fiable y sin interferencias).
            if pedir_hora(text):
                try:
                    with open(SAY_FILE, "w") as f:
                        f.write(hora_en_voz())
                except Exception as e:
                    log("escribir hora error:", e)
                log("Hora respondida por voz.")
                continue

            # Comando ESPECIAL de fecha: responder directamente por voz sin
            # pasar por el modelo ni por el chat (fiable y sin interferencias).
            if pedir_fecha(text):
                try:
                    with open(SAY_FILE, "w") as f:
                        f.write(fecha_en_voz())
                except Exception as e:
                    log("escribir fecha error:", e)
                log("Fecha respondida por voz.")
                continue

            # Comando de voz para parar la música.
            if pedir_parar_musica(text):
                if parar_musica():
                    with open(SAY_FILE, "w") as f:
                        f.write("Música detenida.")
                    log("Música detenida.")
                else:
                    with open(SAY_FILE, "w") as f:
                        f.write("No hay música sonando.")
                    log("No había música sonando.")
                continue

            # Comando de voz para buscar y reproducir música con yt-dlp + mpv.
            if pedir_musica(text):
                consulta = consulta_musica(text)
                if consulta:
                    with open(SAY_FILE, "w") as f:
                        f.write("Buscando y reproduciendo %s." % consulta)
                    log("Música solicitada:", consulta)
                    if reproducir_musica(consulta):
                        log("Música iniciada:", consulta)
                    else:
                        with open(SAY_FILE, "w") as f:
                            f.write("No he podido reproducir %s." % consulta)
                        log("No se pudo reproducir:", consulta)
                continue

            # Comando de voz para abrir YouTube en Firefox.
            if pedir_youtube(text):
                consulta = consulta_youtube(text)
                if abrir_youtube(consulta):
                    with open(SAY_FILE, "w") as f:
                        if consulta:
                            f.write("Abriendo YouTube con la búsqueda de %s." % consulta)
                        else:
                            f.write("Abriendo YouTube.")
                    log("YouTube abierto:", consulta or "(inicio)")
                else:
                    with open(SAY_FILE, "w") as f:
                        f.write("No he podido abrir YouTube.")
                    log("No se pudo abrir YouTube.")
                continue

            entry = {"ts": time.time(), "text": text, "say": deberia_hablar(text)}
            with open(QUEUE_FILE, "a") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        except KeyboardInterrupt:
            log("Daemon detenido.")
            try:
                os.remove(PID_FILE)
            except FileNotFoundError:
                pass
            sys.exit(0)
        except Exception as e:
            log("error:", e)
            time.sleep(1)


if __name__ == "__main__":
    main()