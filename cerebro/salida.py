"""Utilidades de salida de voz compartidas por el puente y la web."""

import os
import re
from pathlib import Path


def limpiar(texto):
    """Quita marcas de markdown que sonarían mal al hablar."""
    texto = re.sub(r"[#*`_>]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def escribir_say(ruta, texto):
    """Escribe la frase que el daemon pronunciará, de forma atómica."""
    texto = limpiar(texto)
    if not texto:
        return False
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(texto, encoding="utf-8")
    os.replace(temporal, ruta)
    return True
