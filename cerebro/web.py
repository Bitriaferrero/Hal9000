"""Servidor web local de HAL9000: estáticos y WebSocket en un solo puerto.

Sirve `web/` por HTTP y la conversación por WebSocket en `/ws`, todo en
127.0.0.1. El chat comparte la misma sesión que el puente de voz.
"""

import asyncio
import json
import re
import shutil
import socket
import subprocess
import mimetypes
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from .salida import escribir_say

BASE = Path(__file__).resolve().parent.parent
WEB = BASE / "web"

GESTOS_VALIDOS = {
    "puno", "palma", "pinza", "pulgar-arriba", "pulgar-abajo",
    "uve", "tres-dedos", "barrido",
}
FUNCIONES_VALIDAS = {
    "nada", "silenciar", "subir", "bajar", "volumen",
    "captura", "play", "siguiente", "anterior", "abrir",
}
RE_COMANDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")

TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".wasm": "application/wasm",
    ".task": "application/octet-stream",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".wav": "audio/wav",
}

PREFIJO_VOZ = 'El usuario habló y dijo: "'
SUFIJO_VOZ = '". Responde en español'


def _texto_usuario(texto):
    """Recupera la frase original de los turnos que envió el puente de voz."""
    if texto.startswith(PREFIJO_VOZ):
        resto = texto[len(PREFIJO_VOZ) :]
        corte = resto.find(SUFIJO_VOZ)
        if corte != -1:
            return resto[:corte].strip()
    return texto


def _respuesta(status, motivo, cuerpo, tipo="text/plain; charset=utf-8"):
    if isinstance(cuerpo, str):
        cuerpo = cuerpo.encode("utf-8")
    cabeceras = Headers()
    cabeceras["Content-Type"] = tipo
    cabeceras["Content-Length"] = str(len(cuerpo))
    cabeceras["Cache-Control"] = "no-store"
    return Response(status, motivo, cabeceras, cuerpo)


class WebHAL:
    def __init__(
        self,
        config,
        sesion,
        log,
        estado_fn=None,
        ruta_say=None,
        max_historial=200,
    ):
        web = config["web"]
        self.host = web["host"]
        self.puerto = web["puerto"]
        self.sesion = sesion
        self.log = log
        self.estado_fn = estado_fn
        self.modelo_id = config["modelo"]["id"]
        self.max_historial = max_historial
        self.timeout = config.get("puente", {}).get("timeout", 120)

        if ruta_say is None:
            daemon = Path(config["daemon"]["dir"]).expanduser()
            if not daemon.is_absolute():
                daemon = BASE / daemon
            ruta_say = daemon / "para_hablar.txt"
        self.ruta_say = Path(ruta_say)
        self.ruta_gestos = BASE / "datos" / "hal" / "gestos.json"

        self.clientes = set()
        self.historial = []
        self._lock_historial = threading.Lock()
        self._turno_lock = None
        self._tareas = set()
        self._parada = None
        self._listo = threading.Event()
        self._loop = None
        self._hilo = None
        self._error = None
        if self.sesion is not None and getattr(self.sesion, "id", None):
            self._cargar_historial()

    # -- historial ----------------------------------------------------------

    @staticmethod
    def _mensaje(rol, texto, ts):
        return {"tipo": "mensaje", "rol": rol, "texto": texto, "ts": int(ts)}

    def _cargar_historial(self):
        """Recupera la conversación de la sesión al arrancar la ventana."""
        try:
            mensajes = self.sesion.servidor.mensajes(self.sesion.id)
        except Exception as e:
            self.log("no se pudo recuperar el historial: %s" % e)
            return

        convertidos = []
        for m in mensajes:
            creado = int((m.get("time") or {}).get("created") or 0)
            tipo = m.get("type")
            if tipo == "user":
                texto = _texto_usuario((m.get("text") or "").strip())
                if texto:
                    convertidos.append(
                        (creado, self._mensaje("usuario", texto, creado))
                    )
            elif tipo == "assistant":
                texto = "\n".join(
                    c.get("text", "")
                    for c in (m.get("content") or [])
                    if isinstance(c, dict) and c.get("type") == "text"
                ).strip()
                if texto:
                    convertidos.append((creado, self._mensaje("hal", texto, creado)))

        convertidos.sort(key=lambda par: par[0])
        with self._lock_historial:
            self.historial = [m for _, m in convertidos[-self.max_historial :]]
        self.log("historial recuperado: %d mensajes" % len(self.historial))

    def _anotar(self, rol, texto):
        mensaje = {
            "tipo": "mensaje",
            "rol": rol,
            "texto": texto,
            "ts": int(time.time() * 1000),
        }
        with self._lock_historial:
            self.historial.append(mensaje)
            if len(self.historial) > self.max_historial:
                del self.historial[: len(self.historial) - self.max_historial]
        return mensaje

    def _instantanea(self):
        with self._lock_historial:
            return list(self.historial)

    def _limpiar_historial(self):
        with self._lock_historial:
            self.historial.clear()

    # -- difusión -----------------------------------------------------------

    async def difundir(self, datos):
        if not self.clientes:
            return
        texto = json.dumps(datos, ensure_ascii=False)
        caidos = []
        for ws in list(self.clientes):
            try:
                await ws.send(texto)
            except Exception:
                caidos.append(ws)
        for ws in caidos:
            self.clientes.discard(ws)

    def publicar(self, rol, texto):
        """Añade un mensaje desde otro hilo (por ejemplo, el puente de voz)."""
        mensaje = self._anotar(rol, texto)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self.difundir(mensaje))
        )

    def publicar_estado(self):
        """Pide desde otro hilo que se reenvíe el estado a la ventana."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self._difundir_estado())
        )

    def publicar_pensando(self, activo):
        """Marca o desmarca el estado «pensando» desde otro hilo."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(
                self.difundir({"tipo": "pensando", "activo": bool(activo)})
            )
        )

    def publicar_onda(self, cual, datos):
        """Envía una forma de onda desde el hilo de audio."""
        if not self.clientes:
            return
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        mensaje = {"tipo": "ondas", cual: datos}
        loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self.difundir(mensaje))
        )

    async def _difundir_estado(self):
        await self.difundir({"tipo": "estado", **await self._estado()})

    # -- estado -------------------------------------------------------------

    async def _estado(self):
        datos = {
            "sesion": self.sesion.id,
            "modelo": self.modelo_id,
            "ocupado": bool(self._turno_lock and self._turno_lock.locked()),
        }
        if self.estado_fn:
            try:
                extra = await asyncio.to_thread(self.estado_fn)
                if isinstance(extra, dict):
                    datos.update(extra)
            except Exception as e:
                self.log("no se pudo consultar el estado: %s" % e)
        return datos

    # -- turnos -------------------------------------------------------------

    # -- gestos -------------------------------------------------------------

    def _leer_gestos(self):
        try:
            datos = json.loads(self.ruta_gestos.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": 1, "gestos": []}
        except Exception as e:
            self.log("gestos ilegibles: %s" % e)
            return {"version": 1, "gestos": [], "ilegible": True}
        if isinstance(datos, dict) and isinstance(datos.get("gestos"), list):
            return datos
        return {"version": 1, "gestos": [], "ilegible": True}

    def _guardar_gestos(self, datos):
        if not isinstance(datos, dict) or not isinstance(datos.get("gestos"), list):
            return False, "formato no válido"
        limpios = []
        for g in datos["gestos"]:
            if not isinstance(g, dict):
                return False, "formato no válido"
            gid = g.get("id")
            funcion = g.get("funcion")
            comando = str(g.get("comando") or "").strip()
            if gid not in GESTOS_VALIDOS:
                return False, "gesto desconocido: %s" % gid
            if funcion not in FUNCIONES_VALIDAS:
                return False, "función desconocida: %s" % funcion
            if funcion == "abrir" and not RE_COMANDO.match(comando):
                return False, "comando no válido en %s" % gid
            limpios.append({
                "id": gid,
                "activo": bool(g.get("activo", True)),
                "funcion": funcion,
                "comando": comando if funcion == "abrir" else "",
            })
        self.ruta_gestos.parent.mkdir(parents=True, exist_ok=True)
        if self.ruta_gestos.exists():
            shutil.copy2(self.ruta_gestos, self.ruta_gestos.with_suffix(".json.bak"))
        self.ruta_gestos.write_text(
            json.dumps({"version": 1, "gestos": limpios}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.log("gestos guardados: " + " ".join(
            "%s=%s%s" % (g["id"], g["funcion"], (":" + g["comando"]) if g["comando"] else "")
            for g in limpios
        ))
        return True, ""

    def _probar_comando(self, comando):
        if not isinstance(comando, str) or not RE_COMANDO.match(comando):
            return False, "comando no válido"
        ruta = shutil.which(comando)
        if not ruta:
            return False, "no encuentro %s en el PATH" % comando
        try:
            subprocess.Popen(
                [ruta],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, ""
        except Exception as e:
            return False, "no se pudo abrir: %s" % e

    def _mpv(self, comando):
        ruta = BASE / "datos" / "musica" / "mpv.sock"
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(1.5)
            s.connect(str(ruta))
            s.sendall((json.dumps({"command": comando}) + "\n").encode())
            s.close()
            return True, ""
        except Exception as e:
            return False, "mpv: %s" % e

    def _ejecutar_gesto(self, funcion, comando):
        if funcion == "silenciar":
            cmd = ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]
        elif funcion == "subir":
            cmd = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%+"]
        elif funcion == "bajar":
            cmd = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"]
        elif funcion == "play":
            lanzador = BASE / "bin" / "hal_musica"
            if not lanzador.exists():
                lanzador = Path.home() / ".local" / "bin" / "hal_musica"
            cmd = [str(lanzador), "toggle"]
        elif funcion == "siguiente":
            return self._mpv(["playlist_next"])
        elif funcion == "anterior":
            return self._mpv(["playlist_prev"])
        elif funcion == "captura":
            carpeta = Path.home() / "Imágenes"
            carpeta.mkdir(exist_ok=True)
            destino = carpeta / time.strftime("hal_%Y%m%d_%H%M%S.png")
            cmd = ["grim", str(destino)]
        elif funcion == "abrir":
            ruta = shutil.which(comando or "")
            if not ruta:
                return False, "no encuentro %s en el PATH" % (comando or "")
            cmd = [ruta]
        elif funcion == "volumen":
            return False, "el volumen continuo va por volumen_nivel"
        else:
            return False, "función no ejecutable"
        try:
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, ""
        except Exception as e:
            return False, str(e)

    def _volumen(self, nivel):
        try:
            subprocess.run(
                ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "%d%%" % nivel],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            )
        except Exception as e:
            self.log("volumen: %s" % e)

    async def _turno(self, texto):
        async with self._turno_lock:
            await self.difundir({"tipo": "pensando", "activo": True})
            try:
                respuesta = await asyncio.to_thread(
                    self.sesion.responder, texto, self.timeout
                )
                mensaje = self._anotar("hal", respuesta)
                await self.difundir(mensaje)
            except Exception as e:
                self.log("error en el chat: %s" % e)
                mensaje = self._anotar("sistema", "No pude responder: %s" % e)
                await self.difundir(mensaje)
            finally:
                await self.difundir({"tipo": "pensando", "activo": False})
        await self.difundir({"tipo": "estado", **await self._estado()})

    # -- conexión -----------------------------------------------------------

    async def _cliente(self, ws):
        self.clientes.add(ws)
        try:
            await ws.send(
                json.dumps(
                    {"tipo": "historial", "mensajes": self._instantanea()},
                    ensure_ascii=False,
                )
            )
            await ws.send(
                json.dumps({"tipo": "estado", **await self._estado()}, ensure_ascii=False)
            )
            async for crudo in ws:
                try:
                    datos = json.loads(crudo)
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(datos, dict):
                    continue
                tipo = datos.get("tipo")

                if tipo == "chat":
                    texto = str(datos.get("texto", "")).strip()
                    if not texto:
                        continue
                    mensaje = self._anotar("usuario", texto)
                    await self.difundir(mensaje)
                    tarea = asyncio.create_task(self._turno(texto))
                    self._tareas.add(tarea)
                    tarea.add_done_callback(self._tareas.discard)

                elif tipo == "hablar":
                    texto = str(datos.get("texto", "")).strip()
                    ok = False
                    if texto:
                        ok = await asyncio.to_thread(
                            escribir_say, self.ruta_say, texto
                        )
                    await ws.send(
                        json.dumps({"tipo": "hablando", "ok": ok}, ensure_ascii=False)
                    )

                elif tipo == "borrar":
                    await asyncio.to_thread(self.sesion.reiniciar)
                    self._limpiar_historial()
                    await self.difundir({"tipo": "limpiado"})
                    await self.difundir({"tipo": "estado", **await self._estado()})

                elif tipo == "gestos_leer":
                    leido = await asyncio.to_thread(self._leer_gestos)
                    await ws.send(json.dumps({
                        "tipo": "gestos_leer", "id": datos.get("id"), "ok": True,
                        "gestos": leido.get("gestos", []),
                        "ilegible": bool(leido.get("ilegible")),
                    }, ensure_ascii=False))

                elif tipo == "gestos_guardar":
                    ok, error = await asyncio.to_thread(
                        self._guardar_gestos, {"gestos": datos.get("gestos")}
                    )
                    await ws.send(json.dumps({
                        "tipo": "gestos_guardar", "id": datos.get("id"),
                        "ok": ok, "error": error,
                        "ruta": str(self.ruta_gestos),
                        "gestos": self._leer_gestos().get("gestos", []) if ok else [],
                    }, ensure_ascii=False))

                elif tipo == "gestos_probar":
                    ok, error = await asyncio.to_thread(
                        self._probar_comando, datos.get("comando")
                    )
                    await ws.send(json.dumps({
                        "tipo": "gestos_probar", "id": datos.get("id"),
                        "ok": ok, "error": error,
                    }, ensure_ascii=False))

                elif tipo == "gesto":
                    gid = str(datos.get("gesto") or "")
                    mapa = {
                        g.get("id"): g
                        for g in self._leer_gestos().get("gestos", [])
                        if isinstance(g, dict)
                    }
                    g = mapa.get(gid)
                    if g and g.get("activo") and g.get("funcion") not in (None, "nada"):
                        ok, error = await asyncio.to_thread(
                            self._ejecutar_gesto, g.get("funcion"), g.get("comando") or ""
                        )
                        self.log("gesto %s -> %s: %s" % (
                            gid, g.get("funcion"), "ok" if ok else error
                        ))
                        await ws.send(json.dumps({
                            "tipo": "gesto", "id": datos.get("id"), "gesto": gid,
                            "funcion": g.get("funcion"), "ok": ok, "error": error,
                        }, ensure_ascii=False))
                    else:
                        await ws.send(json.dumps({
                            "tipo": "gesto", "id": datos.get("id"), "gesto": gid,
                            "ok": False, "error": "sin asignar",
                        }, ensure_ascii=False))

                elif tipo == "volumen_nivel":
                    try:
                        nivel = int(datos.get("valor"))
                    except (TypeError, ValueError):
                        nivel = -1
                    if 0 <= nivel <= 100:
                        await asyncio.to_thread(self._volumen, nivel)

                elif tipo == "estado":
                    await ws.send(
                        json.dumps(
                            {"tipo": "estado", **await self._estado()},
                            ensure_ascii=False,
                        )
                    )

                elif tipo == "ping":
                    await ws.send(
                        json.dumps(
                            {"tipo": "pong", "ts": int(time.time() * 1000)},
                            ensure_ascii=False,
                        )
                    )
        except Exception as e:
            self.log("cliente web desconectado: %s" % e)
        finally:
            self.clientes.discard(ws)

    # -- HTTP ---------------------------------------------------------------

    def _estatico(self, ruta):
        if ruta in ("", "/"):
            ruta = "/index.html"
        rel = ruta.lstrip("/")
        if ".." in Path(rel).parts:
            return _respuesta(404, "Not Found", "No encontrado")
        archivo = (WEB / rel).resolve()
        try:
            archivo.relative_to(WEB.resolve())
        except ValueError:
            return _respuesta(404, "Not Found", "No encontrado")
        if not archivo.is_file():
            return _respuesta(404, "Not Found", "No encontrado")
        cuerpo = archivo.read_bytes()
        tipo = TIPOS.get(archivo.suffix.lower())
        if tipo is None:
            tipo = mimetypes.guess_type(str(archivo))[0] or "application/octet-stream"
        return _respuesta(200, "OK", cuerpo, tipo)

    async def _http(self, connection, request):
        ruta = urlsplit(request.path).path
        if ruta == "/ws":
            return None
        if ruta == "/api/estado":
            datos = {
                "sesion": self.sesion.id,
                "modelo": self.modelo_id,
                "ocupado": bool(self._turno_lock and self._turno_lock.locked()),
            }
            if self.estado_fn:
                try:
                    extra = await asyncio.to_thread(self.estado_fn)
                    if isinstance(extra, dict):
                        datos.update(extra)
                except Exception as e:
                    datos["error"] = str(e)
            return _respuesta(
                200,
                "OK",
                json.dumps(datos, ensure_ascii=False),
                "application/json; charset=utf-8",
            )
        return self._estatico(ruta)

    # -- ciclo de vida ------------------------------------------------------

    async def _servir(self):
        self._loop = asyncio.get_running_loop()
        self._turno_lock = asyncio.Lock()
        self._parada = asyncio.Event()
        async with serve(
            self._cliente,
            self.host,
            self.puerto,
            process_request=self._http,
            max_size=2**20,
        ):
            self.log("ventana web en http://%s:%s" % (self.host, self.puerto))
            self._listo.set()
            await self._parada.wait()
        self.log("ventana web cerrada")

    def _correr(self):
        try:
            asyncio.run(self._servir())
        except Exception as e:
            self._error = e
            self.log("fallo en la ventana web: %s" % e)
            self._listo.set()

    def iniciar(self, espera=15):
        if self._hilo is not None:
            return
        self._hilo = threading.Thread(target=self._correr, name="web", daemon=True)
        self._hilo.start()
        if not self._listo.wait(espera):
            raise RuntimeError("la ventana web no arrancó a tiempo")
        if self._error is not None:
            raise RuntimeError("la ventana web no pudo abrirse: %s" % self._error)

    def parar(self, espera=5):
        loop = self._loop
        if loop is not None and not loop.is_closed() and self._parada is not None:
            loop.call_soon_threadsafe(self._parada.set)
        if self._hilo is not None:
            self._hilo.join(timeout=espera)
            self._hilo = None
