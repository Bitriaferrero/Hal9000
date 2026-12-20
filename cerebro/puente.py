"""Puente entre la cola de voz del daemon y la sesión HAL de OpenCode.

El daemon escribe en `comandos.jsonl` líneas como:

    {"ts": 1234.5, "text": "dime la hora", "say": true}

Este módulo las consume, las envía a la sesión persistente de HAL y, si el
comando pide respuesta hablada, escribe el texto en `para_hablar.txt` para que
el daemon lo pronuncie con Piper.

La sesión es la misma que usa el chat de la ventana, así que voz y texto
comparten conversación. Las rutas son configurables para poder probarlo sin
tocar la instalación real.
"""

import json
import os
import time
from pathlib import Path

from .opencode import ErrorServidor
from .salida import escribir_say, limpiar
from .sesion import SesionHAL

BASE = Path(__file__).resolve().parent.parent


def _instruccion(texto):
    ahora = time.strftime("%Y-%m-%d %H:%M")
    return (
        'El usuario habló y dijo: "%s". Responde en español, breve y natural, '
        "en una o dos frases, sin markdown, sin listas y sin código, como si lo "
        "dijeras en voz alta. Contexto: la fecha y hora actuales son %s."
        % (texto, ahora)
    )


class Puente:
    def __init__(
        self,
        servidor,
        config,
        log,
        sesion=None,
        dir_cola=None,
        dir_datos=None,
        al_mensaje=None,
        al_empezar=None,
        al_terminar=None,
    ):
        daemon = Path(os.path.expanduser(config["daemon"]["dir"]))
        if not daemon.is_absolute():
            daemon = BASE / daemon
        self.cola = (
            Path(dir_cola) / "comandos.jsonl" if dir_cola else daemon / "comandos.jsonl"
        )
        self.say = (
            Path(dir_cola) / "para_hablar.txt" if dir_cola else daemon / "para_hablar.txt"
        )
        self.dir_datos = Path(dir_datos) if dir_datos else BASE / config["rutas"]["datos"]
        self.dir_datos.mkdir(parents=True, exist_ok=True)

        self.servidor = servidor
        self.modelo = config["modelo"]
        self.agente = config["agente"]
        self.opciones = config.get("puente", {})
        self.log = log
        self.al_mensaje = al_mensaje
        self.al_empezar = al_empezar
        self.al_terminar = al_terminar

        if sesion is None:
            sesion = SesionHAL(
                servidor,
                self.modelo,
                self.agente,
                self.dir_datos / "sesion_hal.txt",
                log,
            )
        self.sesion = sesion

        self.archivo_ts = self.dir_datos / "cola_ultimo_ts.txt"
        self._ultimo_ts = self._leer_ts()
        self.parar = False

    # -- persistencia -------------------------------------------------------

    def _leer_ts(self):
        try:
            return float(self.archivo_ts.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return 0.0

    def _guardar_ts(self, ts):
        self._ultimo_ts = ts
        self.archivo_ts.write_text("%.6f\n" % ts, encoding="utf-8")

    # -- avisos a la ventana ------------------------------------------------

    def _avisar(self, rol, texto):
        if not self.al_mensaje:
            return
        try:
            self.al_mensaje(rol, texto)
        except Exception as e:  # nunca debe tumbar el puente
            self.log("no se pudo avisar a la ventana: %s" % e)

    def _aviso(self, funcion, *args):
        if not funcion:
            return
        try:
            funcion(*args)
        except Exception as e:
            self.log("no se pudo avisar a la ventana: %s" % e)

    # -- cola ---------------------------------------------------------------

    def _leer_cola(self):
        try:
            crudo = self.cola.read_text(encoding="utf-8")
        except OSError:
            return []
        nuevos = []
        for linea in crudo.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            try:
                datos = json.loads(linea)
            except json.JSONDecodeError:
                continue
            if not isinstance(datos, dict) or "text" not in datos:
                continue
            if float(datos.get("ts", 0)) > self._ultimo_ts:
                nuevos.append(datos)
        return nuevos

    def _vaciar_cola(self):
        try:
            self.cola.write_text("", encoding="utf-8")
        except OSError:
            pass

    # -- respuesta ----------------------------------------------------------

    def procesar(self, texto, hablar):
        self._aviso(self.al_empezar)
        try:
            respuesta = self.sesion.responder(
                _instruccion(texto), timeout=self.opciones.get("timeout", 120)
            )
            respuesta = limpiar(respuesta)
            self.log("orden %r -> %r" % (texto[:80], respuesta[:120]))
            self._avisar("usuario", texto)
            self._avisar("hal", respuesta)
            if hablar:
                escribir_say(self.say, respuesta)
            return respuesta
        finally:
            self._aviso(self.al_terminar)

    # -- bucle --------------------------------------------------------------

    def tick(self):
        nuevos = self._leer_cola()
        if not nuevos:
            return 0
        self._guardar_ts(max(float(o.get("ts", 0)) for o in nuevos))
        self._vaciar_cola()

        maximo = self.opciones.get("max_lote", 5)
        pendientes = nuevos[-maximo:]
        if len(nuevos) > maximo:
            self.log(
                "%d comandos atrasados; proceso los últimos %d"
                % (len(nuevos), maximo)
            )
        procesados = 0
        for orden in pendientes:
            texto = str(orden.get("text", "")).strip()
            if not texto:
                continue
            try:
                self.procesar(texto, orden.get("say") is True)
                procesados += 1
            except ErrorServidor as e:
                self.log("error procesando %r: %s" % (texto[:60], e))
                self._avisar("sistema", "No pude responder: %s" % e)
        return procesados

    def ejecutar(self):
        intervalo = self.opciones.get("intervalo", 0.5)
        self.log("puente de voz escuchando %s" % self.cola)
        while not self.parar:
            try:
                self.tick()
            except Exception as e:
                self.log("error en el puente: %s" % e)
            time.sleep(intervalo)
