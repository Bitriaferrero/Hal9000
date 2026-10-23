"""Captura de audio para las dos ondas de la ventana.

Hay dos fuentes independientes y ninguna modifica el daemon:

- **Micrófono**: abre un segundo flujo de entrada con sounddevice. En la
  Fase 0 se comprobó que dos flujos simultáneos conviven sin romper el daemon.
- **Voz de HAL**: detecta el proceso `pw-play` que lanza el daemon y lee el
  WAV de Piper que está reproduciendo, enviando su forma de onda a tiempo real.

Los datos se publican como listas de 128 valores en [-1, 1], pensadas para
dibujarse directamente en un canvas.
"""

import os
import threading
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np


def reducir(muestras, puntos=128, ganancia=1.0):
    """Reduce un bloque de audio a `puntos` valores en [-1, 1]."""
    total = (len(muestras) // puntos) * puntos
    if total < puntos:
        return [0.0] * puntos
    trozos = np.asarray(muestras[:total], dtype=np.float32).reshape(puntos, -1)
    valores = trozos.mean(axis=1) * ganancia
    return np.clip(valores, -1.0, 1.0).round(4).tolist()


class Microfono:
    """Segundo flujo de micrófono, solo para dibujar la onda."""

    def __init__(
        self,
        al_onda,
        log,
        rate=16000,
        bloque=800,
        puntos=128,
        ganancia=2.5,
        cada=2,
    ):
        self.al_onda = al_onda
        self.log = log
        self.rate = rate
        self.bloque = bloque
        self.puntos = puntos
        self.ganancia = ganancia
        self.cada = cada
        self._parar = threading.Event()
        self._hilo = None
        self._error_log = False
        self._activo_log = False

    def iniciar(self):
        if self._hilo is not None:
            return
        self._hilo = threading.Thread(
            target=self._correr, name="onda-micro", daemon=True
        )
        self._hilo.start()

    def _correr(self):
        try:
            import sounddevice as sd
        except Exception as e:
            self.log("no se pudo cargar sounddevice para la onda: %s" % e)
            return

        while not self._parar.is_set():
            try:
                with sd.InputStream(
                    samplerate=self.rate,
                    channels=1,
                    dtype="float32",
                    blocksize=self.bloque,
                ) as flujo:
                    if not self._activo_log:
                        self.log("onda de micrófono activa")
                        self._activo_log = True
                    self._error_log = False
                    contador = 0
                    while not self._parar.is_set():
                        datos, _ = flujo.read(self.bloque)
                        contador += 1
                        if contador % self.cada:
                            continue
                        x = datos[:, 0]
                        onda = reducir(x, self.puntos, self.ganancia)
                        try:
                            self.al_onda(onda)
                        except Exception as e:
                            self.log("fallo al publicar la onda del micrófono: %s" % e)
            except Exception as e:
                self._activo_log = False
                if not self._error_log:
                    self.log("no se pudo abrir el micrófono para la onda: %s" % e)
                    self._error_log = True
                self._parar.wait(5)
        self.log("onda de micrófono detenida")

    def parar(self):
        self._parar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=3)


class VozPiper:
    """Sigue los `pw-play` del daemon y dibuja el WAV que está sonando."""

    def __init__(
        self,
        al_onda,
        log,
        intervalo=0.08,
        puntos=128,
        ganancia=1.0,
        dur_bloque=0.05,
    ):
        self.al_onda = al_onda
        self.log = log
        self.intervalo = intervalo
        self.puntos = puntos
        self.ganancia = ganancia
        self.dur_bloque = dur_bloque
        self._parar = threading.Event()
        self._hilo = None
        self._vistos = set()
        self._orden = deque()

    def iniciar(self):
        if self._hilo is not None:
            return
        self._hilo = threading.Thread(
            target=self._correr, name="onda-voz", daemon=True
        )
        self._hilo.start()

    def _correr(self):
        self.log("onda de voz de HAL activa (pw-play)")
        while not self._parar.is_set():
            for ruta in self._buscar():
                if ruta in self._vistos:
                    continue
                self._marcar(ruta)
                if self._parar.is_set():
                    break
                self._reproducir(ruta)
            self._parar.wait(self.intervalo)
        self.log("onda de voz de HAL detenida")

    def _marcar(self, ruta):
        self._vistos.add(ruta)
        self._orden.append(ruta)
        while len(self._orden) > 200:
            self._vistos.discard(self._orden.popleft())

    def _buscar(self):
        """Rutas .wav de los procesos pw-play en marcha."""
        rutas = []
        try:
            entradas = os.listdir("/proc")
        except OSError:
            return rutas
        for entrada in entradas:
            if not entrada.isdigit():
                continue
            try:
                crudo = Path("/proc/%s/cmdline" % entrada).read_bytes()
            except OSError:
                continue
            if b"pw-play" not in crudo:
                continue
            args = [a.decode("utf-8", "replace") for a in crudo.split(b"\0") if a]
            if not args or os.path.basename(args[0]) != "pw-play":
                continue
            for arg in args[1:]:
                base = os.path.basename(arg)
                if base.startswith("tmp") and base.endswith(".wav"):
                    rutas.append(arg)
        return rutas

    def _reproducir(self, ruta):
        try:
            tam = -1
            for _ in range(50):
                nuevo = os.path.getsize(ruta)
                if nuevo == tam and nuevo > 44:
                    break
                tam = nuevo
                if self._parar.wait(0.02):
                    return
            with wave.open(ruta, "rb") as w:
                canales = w.getnchannels()
                ancho = w.getsampwidth()
                rate = w.getframerate()
                frames = w.readframes(w.getnframes())
        except (OSError, wave.Error, EOFError) as e:
            self.log("no se pudo leer el WAV de voz: %s" % e)
            return

        if ancho != 2 or rate <= 0 or not frames:
            return

        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if canales > 1:
            audio = audio.reshape(-1, canales)[:, 0]
        self.log("onda de voz: %.1fs" % (len(audio) / rate))

        paso = max(1, int(rate * self.dur_bloque))
        inicio = time.monotonic()
        for i in range(0, len(audio), paso):
            if self._parar.is_set():
                return
            trozo = audio[i : i + paso]
            onda = reducir(trozo, self.puntos, self.ganancia)
            objetivo = inicio + (i / rate)
            espera = objetivo - time.monotonic()
            if espera > 0 and self._parar.wait(espera):
                return
            try:
                self.al_onda(onda)
            except Exception as e:
                self.log("fallo al publicar la onda de voz: %s" % e)

        try:
            self.al_onda([])
        except Exception:
            pass

    def parar(self):
        self._parar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=3)
