#!/usr/bin/env python3
"""Monitor sin gramática: ver qué transcribe Vosk de verdad (parcial y final)."""
import json, sys, time
import numpy as np
import sounddevice as sd
from vosk import KaldiRecognizer, Model

RATE = 16000
CHUNK = 4000
from rutas import MODELOS

MODEL = str(MODELOS / "vosk-model-small-es-0.42")

model = Model(MODEL)
rec = KaldiRecognizer(model, RATE)

dur = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
print("ESCUCHANDO", dur, "s (SIN gramática). Di HAL 2-3 veces", flush=True)
inicio = time.time()
with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                    blocksize=CHUNK) as stream:
    while time.time() - inicio < dur:
        data, _ = stream.read(CHUNK)
        x = np.clip(data[:, 0], -1, 1)
        rms = float(np.sqrt(np.mean(x ** 2)))
        data_i = (x * 32767 * 0.8).astype(np.int16).tobytes()
        if rec.AcceptWaveform(data_i):
            res = json.loads(rec.Result())
            print("FINAL:", repr(res.get("text")), "rms=" + str(round(rms, 4)), flush=True)
        else:
            part = json.loads(rec.PartialResult())
            t = part.get("partial")
            if t.strip():
                print("parcial:", repr(t), "rms=" + str(round(rms, 4)), flush=True)
print("FIN", flush=True)