"""Sesión persistente de HAL, compartida por voz y texto.

Guarda el id en disco para sobrevivir a reinicios. Si la sesión desaparece
(por ejemplo al borrarla desde la UI), se crea otra al vuelo.

Un cerrojo serializa los turnos: voz y texto pueden llegar a la vez, pero
OpenCode responde de uno en uno y así nadie recibe la respuesta de otro.
"""

import threading
from pathlib import Path

from .opencode import ErrorServidor


class SesionHAL:
    def __init__(self, servidor, modelo, agente, archivo, log):
        self.servidor = servidor
        self.modelo = modelo
        self.agente = agente
        self.archivo = Path(archivo)
        self.log = log
        self._id = self._leer()
        self._turno = threading.Lock()

    @property
    def id(self):
        return self._id

    def _leer(self):
        try:
            return self.archivo.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def _guardar(self, sesion_id):
        self._id = sesion_id
        self.archivo.parent.mkdir(parents=True, exist_ok=True)
        self.archivo.write_text(sesion_id + "\n", encoding="utf-8")

    def _crear(self):
        datos = self.servidor.crear_sesion(self.agente, self.modelo, "HAL9000")
        self._guardar(datos["id"])
        self.log("sesión HAL creada: %s" % datos["id"])
        return datos["id"]

    def actual(self):
        return self._id or self._crear()

    def enviar(self, texto):
        """Envía un texto y devuelve (sesión, marca de tiempo del mensaje)."""
        sesion = self.actual()
        try:
            datos = self.servidor.enviar(sesion, texto)
        except ErrorServidor as e:
            if "HTTP 404" not in str(e):
                raise
            self.log("la sesión anterior ya no existe; creando otra")
            sesion = self._crear()
            datos = self.servidor.enviar(sesion, texto)
        desde = ((datos.get("data") or {}).get("time") or {}).get("created")
        return sesion, desde

    def responder(self, texto, timeout=120):
        """Un turno completo: enviar y esperar la respuesta, sin mezclarse."""
        with self._turno:
            sesion, desde = self.enviar(texto)
            return self.servidor.esperar_respuesta(
                sesion, desde=desde, timeout=timeout
            )

    def reiniciar(self):
        with self._turno:
            if self._id:
                self.servidor.borrar_sesion(self._id)
            self._id = None
            try:
                self.archivo.unlink()
            except OSError:
                pass
            return self._crear()
