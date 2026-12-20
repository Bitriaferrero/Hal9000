"""Rutas del entorno local de HAL9000.

Todo lo que se genera o descarga (venv, modelos, huella de voz, colas y logs)
vive dentro de `entorno/`, en la misma carpeta que el proyecto. Así el
repositorio se puede clonar en cualquier sitio y no depende de `~/.voz-opencode`.

La variable HAL_ENTORNO permite apuntar a otro directorio (útil para pruebas).
"""

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTORNO = Path(os.environ.get("HAL_ENTORNO", RAIZ / "entorno")).expanduser()
MODELOS = ENTORNO / "modelos"
DATOS = ENTORNO / "voz"
VENV = ENTORNO / "venv"
