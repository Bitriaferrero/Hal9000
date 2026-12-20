#!/usr/bin/env python3
"""Cambia el modo de verificación de voz o el umbral.

Uso (desde la carpeta del proyecto):
    entorno/venv/bin/python voz/voz_modo.py                 # ver estado
    entorno/venv/bin/python voz/voz_modo.py registrar       # solo apuntar (no bloquea)
    entorno/venv/bin/python voz/voz_modo.py bloquear        # solo la voz enrolada
    entorno/venv/bin/python voz/voz_modo.py off             # desactivar verificación
    entorno/venv/bin/python voz/voz_modo.py umbral 0.55     # cambiar umbral
"""
import os
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
if DIR not in sys.path:
    sys.path.insert(0, DIR)

from voz_biometria import (  # noqa: E402
    leer_modo, escribir_modo, leer_umbral, UMBRAL_FILE, VerificadorVoz)


def main():
    args = sys.argv[1:]
    if not args:
        v = VerificadorVoz()
        print("modo:    %s" % leer_modo())
        print("umbral:  %.2f" % leer_umbral())
        print("modelo:  %s" % ("disponible" if v.disponible else "NO: " + v.error))
        print("huella:  %s" % ("sí" if v.tiene_perfil else "no"))
        return 0
    if args[0] == "umbral":
        if len(args) != 2:
            print(__doc__)
            return 2
        valor = float(args[1])
        if not 0.0 < valor < 1.0:
            print("El umbral debe estar entre 0 y 1.")
            return 2
        os.makedirs(os.path.dirname(UMBRAL_FILE), exist_ok=True)
        with open(UMBRAL_FILE, "w") as f:
            f.write("%.2f" % valor)
        print("umbral = %.2f" % valor)
        return 0
    if args[0] in ("off", "registrar", "bloquear"):
        escribir_modo(args[0])
        print("modo = %s" % args[0])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
