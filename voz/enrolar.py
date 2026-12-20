#!/usr/bin/env python3
"""Enrolamiento de la huella de voz del usuario.

Graba varias frases con el mismo micrófono y el mismo formato que usa el
daemon, calcula los embeddings (CAM++) y guarda la media en huella_voz.json.

Uso (desde la carpeta del proyecto):
    entorno/venv/bin/python voz/enrolar.py            # enrolar (6 frases)
    entorno/venv/bin/python voz/enrolar.py --probar   # probar la huella actual
    entorno/venv/bin/python voz/enrolar.py --activar  # pasar a modo bloquear

Las frases se piden EN VOZ ALTA con la misma voz del asistente, así que no
hace falta mirar la pantalla: repite lo que oigas.
"""
import argparse
import json
import os
import string
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave

import numpy as np

DIR = os.path.dirname(os.path.abspath(__file__))
if DIR not in sys.path:
    sys.path.insert(0, DIR)

from rutas import DATOS, MODELOS, VENV  # noqa: E402
from voz_biometria import (  # noqa: E402
    VerificadorVoz, MUESTRAS, leer_modo, escribir_modo, leer_umbral)

RATE = 16000
CHUNK = 4000
PIPER = str(VENV / "bin/piper")
VOZ = str(MODELOS / "es_ES-sharvard-medium.onnx")
VOZ_CFG = VOZ + ".json"
SPEAKER = "1"
BEEP = str(DATOS / "beep.wav")
VOSK_DIR = str(MODELOS / "vosk-model-small-es-0.42")

FRASES = [
    "HAL, qué hora es",
    "HAL, dime la fecha",
    "HAL, pon música",
    "HAL, abre YouTube",
    "HAL, qué tal estás",
    "HAL, dime un chiste",
]

# Palabra que debe aparecer en la transcripción de cada muestra. Sirve para
# descartar grabaciones que no son la repetición pedida (TV, ruido, etc.).
CLAVES = {
    "HAL, qué hora es": "hora",
    "HAL, dime la fecha": "fecha",
    "HAL, pon música": "musica",
    "HAL, abre YouTube": "youtube",
    "HAL, qué tal estás": "tal",
    "HAL, dime un chiste": "chiste",
}

_VOSK = None


def _norm(texto):
    t = texto.lower().translate(str.maketrans("", "", string.punctuation + "¿¡"))
    return "".join(c for c in unicodedata.normalize("NFD", t)
                   if unicodedata.category(c) != "Mn")


def _modelo_vosk():
    global _VOSK
    if _VOSK is None:
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        _VOSK = Model(VOSK_DIR)
    return _VOSK


def transcribir_vosk(audio):
    from vosk import KaldiRecognizer
    rec = KaldiRecognizer(_modelo_vosk(), RATE)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("int16").tobytes()
    for i in range(0, len(pcm), 8000):
        rec.AcceptWaveform(pcm[i:i + 8000])
    return json.loads(rec.FinalResult()).get("text", "")


def muestra_valida(audio, frase):
    """¿La muestra contiene de verdad la frase pedida?"""
    t = _norm(transcribir_vosk(audio))
    palabras = t.split()
    if CLAVES.get(frase) and CLAVES[frase] in t:
        return True, t
    if palabras and palabras[0].startswith(("al", "hal", "hola", "ola")) \
            and len(palabras) >= 2:
        return True, t
    return False, t



def hablar(texto):
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            ruta = f.name
        p = subprocess.run([PIPER, "-m", VOZ, "-c", VOZ_CFG, "-s", SPEAKER,
                            "-f", ruta], input=texto.encode(),
                           capture_output=True, timeout=30)
        if p.returncode == 0:
            subprocess.run(["pw-play", ruta], timeout=30,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        os.unlink(ruta)
    except Exception as e:
        print("  (no se pudo reproducir el aviso: %s)" % e)


def grabar(max_s=6.0, min_s=1.2, umbral_min=0.02):
    """Graba desde que empieza el habla hasta ~1 s de silencio.

    El umbral se calcula sobre el suelo de ruido real de la sala, así no se
    dispara con la TV ni con el ventilador, y no graba 6 s de fondo.
    """
    import sounddevice as sd
    frames = []
    hablado = False
    ultima_voz = 0
    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                            blocksize=CHUNK) as stream:
            piso = []
            for _ in range(4):  # ~0.4 s de suelo de ruido
                data, _ = stream.read(CHUNK)
                x = np.clip(data[:, 0], -1, 1)
                piso.append(float(np.sqrt(np.mean(x ** 2))))
            umbral = max(umbral_min, float(np.percentile(piso, 50)) * 2.5)
            inicio = time.time()
            while time.time() - inicio < max_s:
                data, _ = stream.read(CHUNK)
                x = np.clip(data[:, 0], -1, 1)
                rms = float(np.sqrt(np.mean(x ** 2)))
                if rms > umbral:
                    hablado = True
                    ultima_voz = len(frames)
                if hablado:
                    frames.append(x)
                if hablado and len(frames) - ultima_voz >= 4:
                    break
    except Exception as e:
        print("  error de micrófono:", e)
        return None
    if not frames:
        return None
    audio = np.concatenate(frames)
    if len(audio) < int(min_s * RATE):
        return None
    return audio


def guardar_wav(audio, ruta):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("int16").tobytes())


def cos(a, b):
    return float(np.dot(a, b) /
                 (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def enrolar(n_frases, activar):
    ver = VerificadorVoz()
    if not ver.disponible:
        print("ERROR: modelo de biometría no disponible:", ver.error)
        return 1
    print("Enrolamiento de voz. Repite en voz alta cada frase que oigas.")
    print("Habla a tu distancia habitual, con el ruido normal de la sala.\n")
    hablar("Vamos a registrar tu voz. Repite las frases que te diga, "
           "a tu distancia habitual.")
    time.sleep(1.2)

    vectores = []
    for i, frase in enumerate(FRASES[:n_frases], 1):
        print("[%d/%d] Escucha y repite: %r" % (i, n_frases, frase))
        audio = None
        for intento in range(2):
            hablar(("Repite: " if intento == 0 else "Otra vez: ") + frase)
            time.sleep(1.2)
            try:
                subprocess.run(["pw-play", BEEP], timeout=5,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            except Exception:
                pass
            time.sleep(0.35)
            audio = grabar()
            if audio is None:
                print("      no se oyó nada")
                continue
            pico = float(np.max(np.abs(audio)))
            if pico >= 0.99:
                print("      aviso: audio saturado; habla un poco más bajo")
            valida, t = muestra_valida(audio, frase)
            print("      oído: %r" % t)
            if valida:
                break
            print("      no parece la frase pedida; repetimos")
            audio = None
        if audio is None:
            print("      se salta esta muestra")
            continue
        v = ver.embedding(audio)
        if v is None:
            print("      muestra demasiado corta; se salta")
            continue
        vectores.append(v)
        guardar_wav(audio, os.path.join(MUESTRAS, "muestra_%02d.wav" % i))
        print("      ok (%.1f s)" % (len(audio) / RATE))

    if len(vectores) < 3:
        print("\nERROR: solo %d muestras válidas; se necesitan al menos 3."
              % len(vectores))
        return 1

    # Descartar muestras claramente atípicas (TV, fragmentos, ruido).
    if len(vectores) >= 4:
        m = np.mean(vectores, axis=0)
        sims = [cos(v, m) for v in vectores]
        buenos = [v for v, s in zip(vectores, sims) if s >= 0.35]
        if 3 <= len(buenos) < len(vectores):
            print("\nDescartadas %d muestras atípicas."
                  % (len(vectores) - len(buenos)))
            vectores = buenos

    print("\nCalidad de las muestras (similitud entre ellas):")
    malas = 0
    for i in range(len(vectores)):
        for j in range(i + 1, len(vectores)):
            c = cos(vectores[i], vectores[j])
            if c < 0.30:
                malas += 1
                print("  aviso: muestras %d y %d muy distintas (%.2f)"
                      % (i + 1, j + 1, c))
    if malas == 0:
        print("  todas coherentes entre sí")

    datos = ver.guardar_perfil(vectores)
    print("\nHuella guardada: %s" % ver.huella_path)
    print("  muestras=%d dim=%d" % (datos["muestras"], datos["dim"]))
    if activar:
        escribir_modo("bloquear")
        print("  modo: bloquear (solo pasará tu voz)")
    else:
        escribir_modo("registrar")
        print("  modo: registrar (no bloquea todavía; solo apunta la similitud)")
    return 0


def probar():
    ver = VerificadorVoz()
    if not ver.disponible:
        print("ERROR: modelo de biometría no disponible:", ver.error)
        return 1
    if not ver.tiene_perfil:
        print("No hay huella guardada. Ejecuta primero sin --probar.")
        return 1
    print("Modo actual: %s | umbral: %.2f" % (leer_modo(), leer_umbral()))
    print("Di una frase corta (p. ej. 'HAL, qué hora es')...")
    time.sleep(1.0)
    audio = grabar()
    if audio is None:
        print("No se oyó nada.")
        return 1
    sim = ver.similitud(audio)
    if sim is None:
        print("No se pudo calcular la similitud.")
        return 1
    u = leer_umbral()
    print("Similitud: %.3f  ->  %s (umbral %.2f)"
          % (sim, "PASA" if sim >= u else "RECHAZADA", u))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frases", type=int, default=len(FRASES))
    ap.add_argument("--activar", action="store_true",
                    help="pasar a modo bloquear al terminar")
    ap.add_argument("--probar", action="store_true",
                    help="probar la huella actual con una frase")
    args = ap.parse_args()
    if args.probar:
        return probar()
    n = max(3, min(len(FRASES), args.frases))
    return enrolar(n, args.activar)


if __name__ == "__main__":
    sys.exit(main())
