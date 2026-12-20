# Verificación de voz (biometría) — cómo funciona y cómo tocarla

Fecha: 2026-10-23 (rutas actualizadas 2026-12-20)

## Qué hace

El daemon sigue igual (energía → captura → Whisper → comandos), pero entre la
captura y Whisper hay una comprobación de **quién habla**:

1. Se dispara por energía (como antes).
2. Se calcula un *embedding* de voz (modelo CAM++, 192 dimensiones).
3. Se compara con tu huella (`entorno/voz/huella_voz.json`) por similitud
   coseno.
4. Según el resultado y el modo:
   - **modo `registrar`** → pasa siempre, solo apunta la similitud.
   - **modo `bloquear`**:
     - **≥ umbral** (0,42 por defecto) → pasa directo a Whisper.
     - **umbral − 0,10 … umbral** → pasa a Whisper, pero se exige "HAL"
       explícito.
     - **< umbral − 0,10** → se descarta sin gastar Whisper (TV, otras voces).
   - **modo `off`** → no se verifica nada.

Si no hay modelo o huella, el daemon sigue funcionando sin verificación.

## Ficheros

Todo lo generado vive dentro de `entorno/` (ignorado por Git):

| Fichero | Para qué |
|---|---|
| `voz/voz_biometria.py` | embeddings, similitud, modos y umbral |
| `voz/enrolar.py` | grabar/rehacer la huella |
| `voz/voz_modo.py` | ver/cambiar modo y umbral |
| `entorno/voz/huella_voz.json` | tu huella (media de las muestras) |
| `entorno/modelos/campplus.onnx` | modelo de voz (27 MB, local) |
| `entorno/voz/muestras_voz/` | grabaciones del enrolamiento |
| `entorno/voz/modo_verificacion.txt` | `off`, `registrar` o `bloquear` |
| `entorno/voz/umbral_voz.txt` | umbral (0,42 por defecto) |

## Comandos útiles

Ejecuta desde la carpeta del proyecto (`~/1_HAL_OPENCODE`):

```bash
# Ver estado
entorno/venv/bin/python voz/voz_modo.py

# Cambiar modo
entorno/venv/bin/python voz/voz_modo.py registrar   # solo apunta, no bloquea
entorno/venv/bin/python voz/voz_modo.py bloquear    # solo tu voz
entorno/venv/bin/python voz/voz_modo.py off         # desactivar

# Ajustar umbral
entorno/venv/bin/python voz/voz_modo.py umbral 0.55

# Rehacer la huella (mejor con la TV baja/apagada y voz normal)
entorno/venv/bin/python voz/enrolar.py

# Probar la huella con una frase
entorno/venv/bin/python voz/enrolar.py --probar
```

Si has migrado desde `~/.voz-opencode`, el instalador ya copió tu huella,
muestras, modo y umbral a `entorno/voz/`.

## Enrolamiento

El script pide 6 frases **en voz alta** (usa la propia voz del asistente) y
valida cada muestra con Vosk: si la transcripción no contiene la frase pedida,
la repite. Descarta muestras saturadas o atípicas. Necesita al menos 3 válidas.

Consejos: TV baja/apagada, voz normal (sin gritar), distancia habitual.

## Si algo falla

- **Te rechaza a ti** → baja el umbral a 0,38 o 0,35, o rehaz la huella.
- **Pasa la TV** → sube el umbral a 0,50 o 0,55.
- **Se dispara con tu conversación normal** → el modo `bloquear` no evita que
  se transcriba tu voz; solo evita la de la TV. Si molesta, sube el umbral de
  energía o usa `off`.
- **Ver valores** → `tail -f entorno/voz/daemon_log.txt` y busca
  `Biometría (orden): aceptado|duda|rechazado sim=...`.

## Privacidad

Todo es local: el modelo, la huella y las muestras están en `entorno/`
(concretamente `entorno/modelos/campplus.onnx` y `entorno/voz/`). No se envía
audio a ningún servicio y `entorno/` no se sube a Git.
