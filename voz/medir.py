#!/usr/bin/env python3
import sys, time
import numpy as np
import sounddevice as sd

RATE = 16000
CHUNK = 4000

def medir(segundos):
    frames = []
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                        blocksize=CHUNK) as stream:
        inicio = time.time()
        while time.time() - inicio < segundos:
            data, _ = stream.read(CHUNK)
            frames.append(np.clip(data[:, 0], -1, 1))
    audio = np.concatenate(frames)
    rms = audio.reshape(-1, CHUNK).std(axis=1)
    print(f"duracion={len(audio)/RATE:.1f}s")
    print(f"RMS por bloque: min={np.min(rms):.4f} "
          f"p10={np.percentile(rms,10):.4f} "
          f"media={np.mean(rms):.4f} "
          f"p90={np.percentile(rms,90):.4f} "
          f"max={np.max(rms):.4f}")
    print(f"valor p90 de audio absoluto (0..1): {np.percentile(np.abs(audio),90):.4f}")

seg = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0
medir(seg)