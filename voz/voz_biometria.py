#!/usr/bin/env python3
"""Verificación de hablante (huella de voz) para el asistente.

Usa sherpa-onnx + modelo CAM++ (embeddings de 192 dimensiones). La huella se
guarda en ~/.voz-opencode/huella_voz.json y nunca sale del equipo.

Modos (fichero modo_verificacion.txt):
  off        -> no se verifica nada (comportamiento anterior)
  registrar  -> se calcula y se registra la similitud, pero NO se bloquea
  bloquear   -> si la similitud no supera el umbral, se descarta el audio

El modo por defecto es "registrar" mientras no haya huella; si no hay modelo
o huella, el daemon sigue funcionando exactamente como antes.
"""
import json
import os
import time

import numpy as np

BASE = os.path.expanduser("~/.voz-opencode")
MODELO = os.path.join(BASE, "modelos_voz/campplus.onnx")
HUELLA = os.path.join(BASE, "huella_voz.json")
MODO = os.path.join(BASE, "modo_verificacion.txt")
UMBRAL_FILE = os.path.join(BASE, "umbral_voz.txt")
MUESTRAS = os.path.join(BASE, "muestras_voz")

UMBRAL_DEFECTO = 0.42
MIN_SEGUNDOS = 0.8          # por debajo de esto no se verifica (se acepta)
SAMPLE_RATE = 16000


def _coseno(a, b):
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def leer_modo():
    try:
        with open(MODO) as f:
            m = f.read().strip().lower()
        if m in ("off", "registrar", "bloquear"):
            return m
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return "registrar"


def escribir_modo(modo):
    if modo not in ("off", "registrar", "bloquear"):
        raise ValueError("modo inválido: %r" % modo)
    tmp = MODO + ".tmp"
    with open(tmp, "w") as f:
        f.write(modo)
    os.replace(tmp, MODO)


def leer_umbral():
    try:
        with open(UMBRAL_FILE) as f:
            v = float(f.read().strip())
        if 0.0 < v < 1.0:
            return v
    except Exception:
        pass
    return UMBRAL_DEFECTO


class VerificadorVoz:
    def __init__(self, modelo=MODELO, huella=HUELLA):
        self.modelo = modelo
        self.huella_path = huella
        self._ext = None
        self._perfil = None
        self._error = ""
        try:
            import sherpa_onnx
            if not os.path.isfile(modelo):
                raise FileNotFoundError(modelo)
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=modelo, num_threads=1)
            self._ext = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
            if not self._ext.is_ready:
                raise RuntimeError("el modelo de embeddings no está listo")
            self._perfil = self._cargar_perfil()
        except Exception as e:
            self._error = str(e)
            self._ext = None

    @property
    def disponible(self):
        return self._ext is not None

    @property
    def error(self):
        return self._error

    @property
    def tiene_perfil(self):
        return self._perfil is not None

    def _cargar_perfil(self):
        try:
            with open(self.huella_path) as f:
                datos = json.load(f)
            v = np.asarray(datos["vector"], dtype=np.float32)
            if v.ndim != 1 or v.size < 32:
                return None
            n = float(np.linalg.norm(v))
            return v / n if n > 0 else None
        except Exception:
            return None

    def embedding(self, audio):
        """audio: float32 mono a 16 kHz en [-1, 1]. Devuelve vector o None."""
        if self._ext is None or audio is None or len(audio) < int(
                MIN_SEGUNDOS * SAMPLE_RATE):
            return None
        try:
            x = np.asarray(audio, dtype=np.float32)
            x = np.clip(x, -1.0, 1.0)
            s = self._ext.create_stream()
            s.accept_waveform(SAMPLE_RATE, x)
            s.input_finished()
            if not self._ext.is_ready(s):
                return None
            v = np.asarray(self._ext.compute(s), dtype=np.float32)
            if v.ndim != 1 or v.size == 0:
                return None
            return v
        except Exception:
            return None

    def similitud(self, audio):
        emb = self.embedding(audio)
        if emb is None or self._perfil is None:
            return None
        return _coseno(emb, self._perfil)

    def comprobar(self, audio, umbral=None):
        """Devuelve (permitir, similitud, motivo).

        motivo: off | sin_modelo | sin_perfil | corto | aceptado | rechazado
        """
        modo = leer_modo()
        if modo == "off":
            return True, None, "off"
        if self._ext is None:
            return True, None, "sin_modelo"
        if self._perfil is None:
            return True, None, "sin_perfil"
        if audio is None or len(audio) < int(MIN_SEGUNDOS * SAMPLE_RATE):
            return True, None, "corto"
        sim = self.similitud(audio)
        if sim is None:
            return True, None, "sin_vector"
        u = leer_umbral() if umbral is None else umbral
        if modo == "registrar":
            return True, sim, "registrar"
        if sim >= u:
            return True, sim, "aceptado"
        # Zona de duda: no se descarta, pero el daemon exigirá la wake word
        # explícita antes de ejecutar nada. Así una voz parecida no basta.
        if sim >= max(0.0, u - 0.10):
            return True, sim, "duda"
        return False, sim, "rechazado"

    # ---------- enrolamiento ----------
    def guardar_perfil(self, vectores, extra=None):
        vectores = [np.asarray(v, dtype=np.float32) for v in vectores
                    if v is not None]
        if not vectores:
            raise ValueError("no hay vectores válidos")
        m = np.mean(vectores, axis=0)
        n = float(np.linalg.norm(m))
        if n == 0:
            raise ValueError("vector medio nulo")
        m = m / n
        datos = {
            "modelo": os.path.basename(self.modelo),
            "dim": int(m.size),
            "muestras": len(vectores),
            "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "vector": [round(float(x), 6) for x in m],
        }
        if extra:
            datos.update(extra)
        tmp = self.huella_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(datos, f)
        os.replace(tmp, self.huella_path)
        self._perfil = m
        return datos

    def recargar(self):
        self._perfil = self._cargar_perfil()
        return self._perfil is not None
