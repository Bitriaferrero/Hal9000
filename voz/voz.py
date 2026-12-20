#!/usr/bin/env python3
"""
Interfaz por voz para opencode.
Habla -> Whisper (STT) -> opencode run -> espeak (TTS lee la respuesta).
"""
import argparse
import queue
import subprocess
import sys
import tempfile
import time
import os

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

RATE = 16000
BLOCK = 1600
SILENCE_LIMIT = 1.8
MIN_AUDIO_MS = 400
MAX_AUDIO_S = 30

LANG = "es"
MODEL_SIZE = os.environ.get("VOZ_MODEL", "base")


from rutas import MODELOS, VENV

VOICES_DIR = str(MODELOS)
PIPER_BIN = str(VENV / "bin/piper")
PIPER_MODEL = os.path.join(VOICES_DIR, "es_ES-sharvard-medium.onnx")
PIPER_CONFIG = os.path.join(VOICES_DIR, "es_ES-sharvard-medium.onnx.json")


def speak(text):
    """Lee el texto en voz alta con piper (TTS) y lo reproduce con pw-play."""
    clean = text.replace("*", "").replace("```", " ").replace("`", "").strip()
    if not clean:
        return
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        piper = subprocess.Popen(
            [PIPER_BIN, "-m", PIPER_MODEL, "-c", PIPER_CONFIG, "-f", wav_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        piper.communicate(input=clean.encode("utf-8"))
        if piper.returncode != 0:
            print("[TTS piper error]")
            return
        subprocess.Popen(
            ["pw-play", wav_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        print(f"[TTS error] {e}")


def record_until_silent():
    """Graba hasta que haya silencio prolongado. Devuelve array float32 mono 16k."""
    print("\n🎤  HABLA AHORA... (pausa para terminar)", flush=True)
    frames = []
    q = queue.Queue()

    def callback(indata, frames_count, time_info, status):
        q.put(indata.copy())

    quiet_blocks = 0
    has_audio = False
    start = time.time()
    stop_flag = {"stop": False}

    def pulse_auto_terminate():
        pass

    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                        blocksize=BLOCK, callback=callback):
        while True:
            try:
                data = q.get(timeout=0.3)
            except queue.Empty:
                continue
            rms = float(np.sqrt(np.mean(data ** 2)))
            frames.append(data[:, 0])
            if rms < 0.012:
                quiet_blocks += 1
            else:
                has_audio = True
                quiet_blocks = 0
            if quiet_blocks > int(SILENCE_LIMIT / (BLOCK / RATE)) and has_audio:
                break
            if time.time() - start > MAX_AUDIO_S:
                break
            if not has_audio and time.time() - start > 8:
                print("  (sin detectar voz, saliendo)", flush=True)
                return None

    if not has_audio:
        return None
    audio = np.concatenate(frames) if frames else np.array([], dtype=np.float32)
    dur_ms = len(audio) / RATE * 1000
    if dur_ms < MIN_AUDIO_MS:
        print("  (audio demasiado corto)", flush=True)
        return None
    print(f"  ✔ Grabado {dur_ms:.0f}ms", flush=True)
    return audio


def transcribe(audio):
    whisper_dir = str(MODELOS / "whisper")
    os.makedirs(whisper_dir, exist_ok=True)
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8",
                         download_root=whisper_dir)
    segments, info = model.transcribe(audio, language=LANG, beam_size=5)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    print(f"  ✍️  {'Transcribiendo...' if not text else 'Transcripción: ' + text}", flush=True)
    return text


def run_opencode(text, workdir, auto, agent, model):
    """Envía el texto a opencode run y devuelve la salida completa."""
    print(f"  🤖 Enviando a opencode: \"{text}\"", flush=True)
    cmd = ["opencode", "run", text]
    if auto:
        cmd.append("--auto")
    if agent:
        cmd += ["--agent", agent]
    if model:
        cmd += ["--model", model]
    if workdir:
        cmd += ["--dir", workdir]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return output.strip()
    except subprocess.TimeoutExpired:
        return "La tarea tardó demasiado y se detuvo por tiempo."
    except Exception as e:
        return f"Error ejecutando opencode: {e}"


def summarize_answer(output):
    """Extrae la parte más relevante de la respuesta de opencode para leerla."""
    if not output:
        return "No hubo respuesta de opencode."
    lines = [l for l in output.splitlines() if l.strip()]
    if len(lines) <= 6:
        return output
    # Quitar ruido de herramientas; intentar coger las primeras líneas relevantes
    head = "\n".join(lines[:6])
    return head + "  ..."


def main():
    ap = argparse.ArgumentParser(description="Habla con opencode por voz")
    ap.add_argument("--dir", help="Directorio de trabajo para opencode")
    ap.add_argument("--no-auto", action="store_true", help="No auto-aprobar acciones")
    ap.add_argument("--agent", help="Agente opencode a usar")
    ap.add_argument("--model", help="Modelo opencode a usar")
    ap.add_argument("--text", help="Usar texto en lugar de micrófono (modo test)")
    args = ap.parse_args()

    workdir = args.dir or os.getcwd()
    auto = not args.no_auto

    if args.text:
        user_text = args.text
    else:
        audio = record_until_silent()
        if audio is None:
            speak("No escuché nada. Inténtalo de nuevo.")
            return
        user_text = transcribe(audio)
        if not user_text:
            speak("No entendí lo que dijiste.")
            return

    speak("Un momento, estoy trabajando en eso.")
    print(f"\n📝 Instrucción: {user_text}\n", flush=True)

    output = run_opencode(user_text, workdir, auto, args.agent, args.model)

    print("\n--- Respuesta de opencode (resumen) ---")
    print(output[:3000])
    print("----------------------------------------\n")

    speak("Listo. Resumen de la respuesta:")
    speak(summarize_answer(output))


if __name__ == "__main__":
    main()
