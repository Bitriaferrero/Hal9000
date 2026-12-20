#!/usr/bin/env python3
"""Monitor en vivo: muestra lo que Vosk oye (parcial y final) y el RMS."""
import json, sys, time
import numpy as np
import sounddevice as sd
from vosk import KaldiRecognizer, Model

RATE = 16000
CHUNK = 4000
from rutas import MODELOS

MODEL = str(MODELOS / "vosk-model-small-es-0.42")

grammar = json.dumps(["hal", "[unk]"])
model = Model(MODEL)
rec = KaldiRecognizer(model, RATE, grammar)

dur = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0
print("ESCUCHANDO", dur, "s... di HAL", flush=True)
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
            print("parcial:", repr(part.get("partial")), "rms=" + str(round(rms, 4)), flush=True)
print("FIN", flush=True)