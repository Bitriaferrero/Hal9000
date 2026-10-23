#!/usr/bin/env python3
"""HAL9000 — punto de arranque único.

Uso:
    python CEREBRO.py               arranca todo y abre la ventana
    python CEREBRO.py --sin-ventana arranca sin abrir Chrome (para pruebas)
    python CEREBRO.py --test        prueba el modelo de extremo a extremo y cierra
    python CEREBRO.py --puente      activa el puente de voz aunque esté apagado

El servidor de OpenCode queda oculto en 127.0.0.1 y la interfaz se sirve en
otro puerto local. Nada sale de la máquina.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from cerebro.ondas import Microfono, VozPiper  # noqa: E402
from cerebro.sesion import SesionHAL  # noqa: E402
from cerebro.supervisor import Supervisor  # noqa: E402
from cerebro.web import WebHAL  # noqa: E402


def crear_sesion(supervisor):
    sesion = SesionHAL(
        supervisor.servidor,
        supervisor.cfg["modelo"],
        supervisor.cfg["agente"],
        supervisor.dir_datos / "sesion_hal.txt",
        supervisor.log,
    )
    if sesion.id is None:
        sesion.actual()
    return sesion


def arrancar_puente(supervisor, sesion, web=None, forzar=False):
    """Lanza el puente de voz si está activado en la configuración."""
    activo = supervisor.cfg.get("puente", {}).get("activo", False) or forzar
    if not activo:
        supervisor.log("puente de voz desactivado (config.json → puente.activo)")
        return None
    plugin = Path(os.path.expanduser("~/.config/opencode/plugins/voice.js"))
    if plugin.exists():
        supervisor.log(
            "AVISO: voice.js sigue presente; desactívalo para evitar dobles respuestas"
        )
    from cerebro.puente import Puente

    def _empezar():
        web.publicar_pensando(True)

    def _terminar():
        web.publicar_pensando(False)
        web.publicar_estado()

    puente = Puente(
        supervisor.servidor,
        supervisor.cfg,
        supervisor.log,
        sesion=sesion,
        al_mensaje=web.publicar if web is not None else None,
        al_empezar=_empezar if web is not None else None,
        al_terminar=_terminar if web is not None else None,
    )
    hilo = threading.Thread(target=puente.ejecutar, name="puente", daemon=True)
    hilo.start()
    return puente


def abrir_ventana(config, log):
    """Abre la interfaz como ventana de aplicación, sin barra de navegador."""
    host = config["web"]["host"]
    puerto = config["web"]["puerto"]
    url = "http://%s:%s/" % (host, puerto)

    binario = None
    for nombre in (
        "google-chrome-stable",
        "google-chrome",
        "chromium",
        "chromium-browser",
        "brave-browser",
    ):
        binario = shutil.which(nombre)
        if binario:
            break
    if not binario:
        log("no encuentro Chrome; abre %s en el navegador" % url)
        return None

    perfil = BASE / config["rutas"]["datos"] / "navegador"
    perfil.mkdir(parents=True, exist_ok=True)
    try:
        proceso = subprocess.Popen(
            [
                binario,
                "--app=" + url,
                "--user-data-dir=" + str(perfil),
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-session-crashed-bubble",
                "--hide-crash-restore-bubble",
                "--disable-features=Translate,MediaRouter",
                "--password-store=basic",
                "--window-size=1280,900",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as e:
        log("no se pudo abrir la ventana: %s" % e)
        return None
    log("ventana abierta en %s (pid %s)" % (url, proceso.pid))
    return proceso


def cerrar_ventana(proceso, log):
    if proceso is None or proceso.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proceso.pid), signal.SIGTERM)
    except OSError:
        proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proceso.pid), signal.SIGKILL)
        except OSError:
            proceso.kill()


def arrancar_audio(supervisor, web, sin_audio=False):
    """Arranca las dos ondas de la ventana, si están activadas."""
    if sin_audio:
        supervisor.log("audio de las ondas desactivado (--sin-audio)")
        return []
    opciones = supervisor.cfg.get("audio", {})
    componentes = []
    if opciones.get("micro", True):
        micro = Microfono(
            lambda onda: web.publicar_onda("micro", onda),
            supervisor.log,
        )
        micro.iniciar()
        componentes.append(micro)
    if opciones.get("voz", True):
        voz = VozPiper(
            lambda onda: web.publicar_onda("hal", onda),
            supervisor.log,
        )
        voz.iniciar()
        componentes.append(voz)
    return componentes


def main():
    analizador = argparse.ArgumentParser(
        prog="CEREBRO.py", description="HAL9000: asistente de voz local"
    )
    analizador.add_argument(
        "--test",
        action="store_true",
        help="arranca, prueba el modelo de extremo a extremo y cierra",
    )
    analizador.add_argument(
        "--puente",
        action="store_true",
        help="activa el puente de voz aunque config.json lo tenga desactivado",
    )
    analizador.add_argument(
        "--sin-ventana",
        action="store_true",
        help="no abre Chrome; la interfaz queda disponible en el puerto local",
    )
    analizador.add_argument(
        "--sin-audio",
        action="store_true",
        help="no captura audio para las ondas (útil para pruebas)",
    )
    args = analizador.parse_args()

    supervisor = Supervisor()

    def al_recibir_senal(signum, frame):
        supervisor.detener()

    signal.signal(signal.SIGINT, al_recibir_senal)
    signal.signal(signal.SIGTERM, al_recibir_senal)

    codigo = 0
    puente = None
    web = None
    ventana = None
    audio = []
    try:
        supervisor.arrancar()
        if args.test:
            codigo = supervisor.autotest()
        else:
            sesion = crear_sesion(supervisor)
            web = WebHAL(
                supervisor.cfg,
                sesion,
                supervisor.log,
                estado_fn=lambda: {
                    "servidor": supervisor.servidor.vivo(),
                    "daemon": supervisor.daemon_vivo(),
                    "puente": puente is not None,
                },
            )
            puente = arrancar_puente(
                supervisor, sesion, web=web, forzar=args.puente
            )
            web.iniciar()
            audio = arrancar_audio(supervisor, web, args.sin_audio)
            if not args.sin_ventana:
                ventana = abrir_ventana(supervisor.cfg, supervisor.log)
            supervisor.vigilar()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        supervisor.log("ERROR: %s" % e)
        codigo = 1
    finally:
        for componente in audio:
            componente.parar()
        if web is not None:
            web.parar()
        if puente is not None:
            puente.parar = True
        cerrar_ventana(ventana, supervisor.log)
        supervisor.parar()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
