# Verificación de voz (biometría) — cómo funciona y cómo tocarla

Fecha: 2026-10-23

## Qué hace

El daemon sigue igual (energía → captura → Whisper → comandos), pero entre la
captura y Whisper hay ahora una comprobación de **quién habla**:

1. Se dispara por energía (como antes).
2. Se calcula un *embedding* de voz (modelo CAM++, 192 dimensiones).
3. Se compara con tu huella (`huella_voz.json`) por similitud coseno.
4. Según el resultado:
   - **≥ 0,60** → pasa directo a Whisper.
   - **0,50–0,60** → pasa a Whisper, pero se exige "HAL" explícito.
   - **< 0,50** → se descarta sin gastar Whisper (TV, otras voces).

La voz de Piper, el modelo Whisper `base` y RNNoise **no se han tocado**.

## Ficheros

| Fichero | Para qué |
|---|---|
| `voz_biometria.py` | embeddings, similitud, modos y umbral |
| `huella_voz.json` | tu huella (media de las muestras) |
| `modelos_voz/campplus.onnx` | modelo de voz (27 MB, local) |
| `muestras_voz/` | grabaciones del enrolamiento |
| `modo_verificacion.txt` | `off`, `registrar` o `bloquear` |
| `umbral_voz.txt` | umbral (0,60 actual) |
| `enrolar.py` | grabar/rehacer la huella |
| `voz_modo.py` | ver/cambiar modo y umbral |

## Comandos útiles

```bash
cd ~/.voz-opencode

# Ver estado
./venv/bin/python voz_modo.py

# Cambiar modo
./venv/bin/python voz_modo.py registrar   # solo apunta, no bloquea
./venv/bin/python voz_modo.py bloquear    # solo tu voz
./venv/bin/python voz_modo.py off         # desactivar

# Ajustar umbral
./venv/bin/python voz_modo.py umbral 0.55

# Rehacer la huella (mejor con la TV baja/apagada y voz normal)
./venv/bin/python enrolar.py

# Probar la huella con una frase
./venv/bin/python enrolar.py --probar
```

## Enrolamiento

El script pide 6 frases **en voz alta** (usa la propia voz del asistente) y
valida cada muestra con Vosk: si la transcripción no contiene la frase pedida,
la repite. Descarta muestras saturadas o atípicas. Necesita al menos 3 válidas.

Consejos: TV baja/apagada, voz normal (sin gritar), distancia habitual.

## Si algo falla

- **Te rechaza a ti** → baja el umbral a 0,55 o 0,50, o rehaz la huella.
- **Pasa la TV** → sube el umbral a 0,65.
- **Se dispara con tu conversación normal** → el modo `bloquear` no evita que
  se transcriba tu voz; solo evita la de la TV. Si molesta, sube el umbral de
  energía o usa `off`.
- **Ver valores** → `tail -f ~/.voz-opencode/daemon_log.txt` y busca
  `Biometría (orden): aceptado|duda|rechazado sim=...`.

## Revertir

Copias de seguridad hechas antes de los cambios:

```bash
cp daemon.py.bak.20261023-190915 daemon.py
cp ~/.config/opencode/plugins/voice.js.bak.20261023-190915 \
   ~/.config/opencode/plugins/voice.js
```

Después, reiniciar el daemon. La biometría no afecta a los modelos ni a los
comandos existentes.

## Privacidad

Todo es local: el modelo, la huella y las muestras están en `~/.voz-opencode`.
No se envía audio a ningún servicio.
