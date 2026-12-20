"""Arranque, vigilancia y cierre ordenado de los procesos de HAL9000.

Gestiona dos procesos:

- `opencode serve` en localhost, con configuración aislada (sin plugins).
- `voz/daemon.py` con el Python de `entorno/venv`.

Si el daemon ya estaba en marcha, se adopta y no se toca al salir.
"""

import json
import os
import secrets
import signal
import subprocess
import threading
import time
from pathlib import Path

from .opencode import ErrorServidor, Servidor

BASE = Path(__file__).resolve().parent.parent


def cargar_config(ruta=None):
    ruta = Path(ruta) if ruta else BASE / "config.json"
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def _expandir(ruta):
    """Convierte una ruta de config.json en absoluta.

    Las rutas relativas se resuelven desde la carpeta del proyecto, no desde
    el directorio actual, para que funcione igual al arrancar desde cualquier
    sitio.
    """
    ruta = Path(os.path.expanduser(str(ruta)))
    return ruta if ruta.is_absolute() else BASE / ruta


class Supervisor:
    def __init__(self, config=None):
        self.cfg = config or cargar_config()
        self.dir_datos = BASE / self.cfg["rutas"]["datos"]
        self.dir_tts = BASE / self.cfg["rutas"]["tts"]
        self.log_path = BASE / self.cfg["rutas"]["log"]
        self.dir_datos.mkdir(parents=True, exist_ok=True)
        self.dir_tts.mkdir(parents=True, exist_ok=True)

        self.password = self._leer_password()
        servidor = self.cfg["servidor"]
        self.servidor = Servidor(servidor["host"], servidor["puerto"], self.password)

        self.proc_servidor = None
        self.proc_daemon = None
        self.daemon_adoptado = False
        self.reinicios = {"servidor": 0, "daemon": 0}
        self.parando = False
        self._parada = threading.Event()

    # -- utilidades ---------------------------------------------------------

    def log(self, mensaje):
        linea = "[cerebro %s] %s" % (time.strftime("%H:%M:%S"), mensaje)
        print(linea, flush=True)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(linea + "\n")
        except OSError:
            pass

    def _leer_password(self):
        ruta = self.dir_datos / "servidor_password.txt"
        if ruta.exists():
            return ruta.read_text(encoding="utf-8").strip()
        password = secrets.token_urlsafe(32)
        ruta.write_text(password + "\n", encoding="utf-8")
        os.chmod(ruta, 0o600)
        return password

    def _daemon_pid(self):
        """PID del daemon solo si sigue vivo y su cmdline es la nuestra."""
        dir_daemon = _expandir(self.cfg["daemon"]["dir"])
        try:
            pid = int((dir_daemon / "daemon.pid").read_text().strip())
        except (OSError, ValueError):
            return None
        try:
            os.kill(pid, 0)
        except OSError:
            return None
        try:
            cmdline = Path("/proc/%d/cmdline" % pid).read_bytes().decode(
                "utf-8", "replace"
            )
        except OSError:
            return None
        return pid if "daemon.py" in cmdline else None

    def daemon_vivo(self):
        return self._daemon_pid() is not None

    def _terminar(self, proceso, nombre):
        if proceso is None or proceso.poll() is not None:
            return
        self.log("parando %s (pid %s)" % (nombre, proceso.pid))
        try:
            os.killpg(os.getpgid(proceso.pid), signal.SIGTERM)
        except OSError:
            proceso.terminate()
        try:
            proceso.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.log("%s no termina; forzando" % nombre)
            try:
                os.killpg(os.getpgid(proceso.pid), signal.SIGKILL)
            except OSError:
                proceso.kill()
            proceso.wait(timeout=5)

    # -- arranque -----------------------------------------------------------

    def arrancar_servidor(self):
        if self.servidor.vivo():
            self.log("servidor ya responde en %s; se adopta" % self.servidor.base)
            return
        servidor = self.cfg["servidor"]
        binario = _expandir(servidor["binario"])
        if not binario.exists():
            raise RuntimeError("no existe el binario de OpenCode: %s" % binario)

        dir_config = BASE / "entorno" / "opencode"
        if not (dir_config / "opencode.jsonc").exists():
            raise RuntimeError(
                "falta entorno/opencode/opencode.jsonc; ejecuta ./instalar.sh"
            )

        entorno = os.environ.copy()
        entorno["OPENCODE_CONFIG_DIR"] = str(dir_config)
        entorno["OPENCODE_SERVER_PASSWORD"] = self.password

        registro = open(self.dir_datos / "opencode_serve.log", "ab")
        self.log("arrancando servidor oculto en %s" % self.servidor.base)
        self.proc_servidor = subprocess.Popen(
            [
                str(binario),
                "serve",
                "--hostname",
                servidor["host"],
                "--port",
                str(servidor["puerto"]),
            ],
            cwd=str(BASE),
            env=entorno,
            stdout=registro,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        registro.close()

        limite = time.time() + self.cfg["tiempos"]["arranque_servidor"]
        while time.time() < limite:
            if self.servidor.vivo():
                self.log("servidor listo (pid %s)" % self.proc_servidor.pid)
                return
            if self.proc_servidor.poll() is not None:
                break
            time.sleep(0.4)
        raise RuntimeError(
            "el servidor no respondió. Revisa %s"
            % (self.dir_datos / "opencode_serve.log")
        )

    def arrancar_daemon(self):
        pid = self._daemon_pid()
        if pid:
            self.daemon_adoptado = True
            self.log("daemon ya en marcha (pid %s); se adopta" % pid)
            return
        daemon = self.cfg["daemon"]
        dir_daemon = _expandir(daemon["dir"])
        python = _expandir(daemon["python"])
        script = _expandir(daemon["script"])
        ruta_log = _expandir(daemon.get("log", dir_daemon / "daemon_log.txt"))
        if not python.exists() or not script.exists():
            raise RuntimeError(
                "no encuentro el entorno del daemon; ejecuta ./instalar.sh"
            )

        entorno = os.environ.copy()
        entorno["TMPDIR"] = str(self.dir_tts)

        ruta_log.parent.mkdir(parents=True, exist_ok=True)
        registro = open(ruta_log, "ab")
        self.log("arrancando daemon de voz")
        self.proc_daemon = subprocess.Popen(
            [str(python), str(script)],
            cwd=str(dir_daemon),
            env=entorno,
            stdout=registro,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        registro.close()

        limite = time.time() + self.cfg["tiempos"]["arranque_daemon"]
        while time.time() < limite:
            if self._daemon_pid():
                self.log("daemon listo (pid %s)" % self.proc_daemon.pid)
                return
            if self.proc_daemon.poll() is not None:
                break
            time.sleep(0.4)
        raise RuntimeError("el daemon no arrancó. Revisa %s" % ruta_log)

    def comprobar(self):
        modelo = self.cfg["modelo"]
        agente = self.cfg["agente"]
        if not self.servidor.tiene_modelo(modelo["id"]):
            raise RuntimeError("el modelo %s no está disponible" % modelo["id"])
        if not self.servidor.tiene_agente(agente):
            raise RuntimeError("el agente %s no está disponible" % agente)
        self.log(
            "modelo %s (%s) y agente %s disponibles"
            % (modelo["id"], modelo.get("variante", "default"), agente)
        )

    def arrancar(self):
        self.arrancar_servidor()
        self.comprobar()
        self.arrancar_daemon()

    # -- vigilancia ---------------------------------------------------------

    def _reiniciar(self, componente, funcion):
        maximo = self.cfg["tiempos"]["reinicios_maximos"]
        if self.reinicios[componente] >= maximo:
            self.log("%s caído; se agotaron los reinicios" % componente)
            return
        self.reinicios[componente] += 1
        self.log(
            "reiniciando %s (%d/%d)"
            % (componente, self.reinicios[componente], maximo)
        )
        try:
            funcion()
        except Exception as e:
            self.log("fallo al reiniciar %s: %s" % (componente, e))

    def vigilar(self):
        self.log("vigilando procesos (Ctrl+C para salir)")
        while not self.parando:
            if self._parada.wait(self.cfg["tiempos"]["vigilancia"]):
                break
            if self.parando:
                break
            if self.proc_servidor and self.proc_servidor.poll() is not None:
                self._reiniciar("servidor", self.arrancar_servidor)
            elif not self.servidor.vivo():
                self.log("el servidor no responde")
                self._reiniciar("servidor", self.arrancar_servidor)

            if self.daemon_adoptado:
                if self._daemon_pid() is None:
                    self.log("el daemon adoptado se ha detenido")
                    self.daemon_adoptado = False
                    self._reiniciar("daemon", self.arrancar_daemon)
            elif self.proc_daemon and self.proc_daemon.poll() is not None:
                self._reiniciar("daemon", self.arrancar_daemon)

    # -- parada -------------------------------------------------------------

    def detener(self):
        """Señal de parada inmediata (la usa el manejador de señales)."""
        self.parando = True
        self._parada.set()

    def parar(self):
        self.parando = True
        self._terminar(self.proc_servidor, "servidor")
        if self.daemon_adoptado:
            self.log("el daemon ya estaba en marcha; se deja funcionando")
        else:
            self._terminar(self.proc_daemon, "daemon")
        self.log("cerrado")

    # -- prueba de extremo a extremo ---------------------------------------

    def autotest(self):
        modelo = self.cfg["modelo"]
        agente = self.cfg["agente"]
        self.log("prueba de extremo a extremo con el modelo real")
        inicio = time.time()
        try:
            respuesta = self.servidor.preguntar(
                agente,
                modelo,
                "Responde solo con la palabra: ok",
                timeout=120,
            )
        except ErrorServidor as e:
            self.log("FALLO: %s" % e)
            return 1
        duracion = time.time() - inicio
        self.log("respuesta en %.1fs: %r" % (duracion, respuesta[:200]))
        if "ok" in respuesta.lower():
            self.log("FASE 1 CORRECTA")
            return 0
        self.log("respuesta inesperada")
        return 1
