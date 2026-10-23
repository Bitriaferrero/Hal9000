"""Cliente HTTP mínimo para el servidor OpenCode local.

No habla con internet: solo con `opencode serve` en 127.0.0.1. La autenticación
es Basic con usuario `opencode` y la contraseña que genera el supervisor.
"""

import base64
import json
import time
import urllib.error
import urllib.request


class ErrorServidor(Exception):
    """Fallo al hablar con el servidor local de OpenCode."""


class Servidor:
    def __init__(self, host, puerto, password, timeout=60):
        self.base = "http://%s:%s" % (host, puerto)
        credencial = base64.b64encode(("opencode:" + password).encode()).decode()
        self._auth = "Basic " + credencial
        self.timeout = timeout

    # -- transporte ---------------------------------------------------------

    def _peticion(self, ruta, metodo="GET", cuerpo=None, timeout=None):
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        cabeceras = {"Authorization": self._auth}
        if datos is not None:
            cabeceras["Content-Type"] = "application/json"
        peticion = urllib.request.Request(
            self.base + ruta, data=datos, headers=cabeceras, method=metodo
        )
        try:
            with urllib.request.urlopen(peticion, timeout=timeout or self.timeout) as r:
                texto = r.read().decode("utf-8", "replace")
                return json.loads(texto) if texto.strip() else {}
        except urllib.error.HTTPError as e:
            detalle = e.read().decode("utf-8", "replace")[:600]
            raise ErrorServidor(
                "%s %s -> HTTP %s: %s" % (metodo, ruta, e.code, detalle)
            ) from None
        except Exception as e:
            raise ErrorServidor(
                "%s %s -> %s: %s" % (metodo, ruta, type(e).__name__, e)
            ) from None

    # -- consultas ----------------------------------------------------------

    def vivo(self):
        """¿Responde el servidor? Devuelve True/False sin lanzar excepción."""
        try:
            self._peticion("/api/info", timeout=3)
            return True
        except ErrorServidor:
            return False

    def info(self):
        return self._peticion("/api/info", timeout=5)

    def modelos(self):
        return self._peticion("/api/model").get("data", [])

    def tiene_modelo(self, modelo_id):
        return any(m.get("id") == modelo_id for m in self.modelos())

    def agentes(self):
        return self._peticion("/api/agent").get("data", [])

    def tiene_agente(self, agente_id):
        return any(a.get("id") == agente_id for a in self.agentes())

    # -- sesiones -----------------------------------------------------------

    def crear_sesion(self, agente, modelo, titulo="HAL9000"):
        cuerpo = {
            "title": titulo,
            "agent": agente,
            "model": {
                "providerID": modelo["proveedor"],
                "id": modelo["id"],
                "variant": modelo.get("variante", "default"),
            },
        }
        return self._peticion("/api/session", "POST", cuerpo)["data"]

    def enviar(self, sesion_id, texto):
        return self._peticion(
            "/api/session/%s/prompt" % sesion_id, "POST", {"text": texto}
        )
    def mensajes(self, sesion_id):
        return self._peticion("/api/session/%s/message" % sesion_id).get("data", [])

    def borrar_sesion(self, sesion_id):
        try:
            self._peticion("/api/session/%s" % sesion_id, "DELETE", timeout=10)
        except ErrorServidor:
            pass

    def esperar_respuesta(self, sesion_id, desde=None, timeout=180, intervalo=0.4):
        """Espera al turno más reciente y devuelve su texto.

        `desde` es la marca de tiempo (ms) del mensaje del usuario: solo se
        consideran respuestas posteriores, para no devolver el turno anterior.
        """
        limite = time.time() + timeout
        while time.time() < limite:
            mejor = None
            for m in self.mensajes(sesion_id):
                if m.get("type") != "assistant":
                    continue
                creado = (m.get("time") or {}).get("created", 0)
                if desde is not None and creado < desde:
                    continue
                if mejor is None or creado >= (mejor.get("time") or {}).get("created", 0):
                    mejor = m
            if mejor is not None:
                error = mejor.get("error")
                if error:
                    mensaje = error.get("message") or error.get("type") or "error"
                    raise ErrorServidor("turno fallido: %s" % mensaje)
                if mejor.get("finish") in ("stop", "error"):
                    texto = "".join(
                        c.get("text", "")
                        for c in (mejor.get("content") or [])
                        if isinstance(c, dict) and c.get("type") == "text"
                    ).strip()
                    if texto:
                        return texto
            time.sleep(intervalo)
        raise ErrorServidor("sin respuesta tras %ss" % timeout)

    def preguntar(self, agente, modelo, texto, sesion_id=None, timeout=180):
        """Crea (o reutiliza) una sesión y devuelve la respuesta."""
        propia = sesion_id is None
        if propia:
            sesion_id = self.crear_sesion(agente, modelo)["id"]
        try:
            datos = self.enviar(sesion_id, texto)
            desde = ((datos.get("data") or {}).get("time") or {}).get("created")
            return self.esperar_respuesta(sesion_id, desde=desde, timeout=timeout)
        finally:
            if propia:
                self.borrar_sesion(sesion_id)
