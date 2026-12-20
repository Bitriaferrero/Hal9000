# HAL9000 — Plan de construcción

Asistente de voz local con UI web propia, biometría y OpenCode oculto como cerebro.

Fecha: 2026-10-23
Estado: fases 0–7 completadas

---

## 1. Objetivo

Tener un asistente en casa que:

- escucha solo la voz del usuario (biometría ya entrenada),
- responde por voz y por texto,
- usa el modelo `deepseek-v4.1-flash-free` sin coste,
- se arranca con un único comando y abre su propia ventana,
- no requiere abrir la interfaz de OpenCode.

## 2. Principio rector

**No se toca nada de lo que ya funciona.**

- `~/.voz-opencode` se queda como está: huella, muestras, umbral, modelos, daemon.
- `~/.config/opencode` se queda como está: plugins, configuración, sesiones.
- `1_HAL_OPENCODE` **reutiliza**, no duplica.

## 3. Arquitectura

```
CEREBRO.py  (orquestador, único punto de arranque)
├── opencode serve   127.0.0.1:4096   (oculto, config aislada)
├── daemon.py        ~/.voz-opencode  (sin modificaciones)
├── servidor web     127.0.0.1:8765
└── Chrome --app     http://127.0.0.1:8765
```

### Por qué un servidor oculto

La capa gratuita de OpenCode solo se puede usar **desde OpenCode**. Un servidor
OpenCode local *es* OpenCode, así que el modelo sigue siendo gratis y legal.
No se imita ninguna cabecera ni se simula ser otro cliente.

### Por qué no se modifica el daemon

El daemon ya publica lo necesario:

- `~/.voz-opencode/estado.txt` → `listening`, `recording`, `verificando`, `processing`.
- El micrófono se abre con PipeWire, que admite varios clientes simultáneos.
- Existe un monitor del altavoz por defecto para leer la salida real.

Por tanto las ondas son reales **sin añadir una sola línea** al daemon.

## 4. Estructura de carpetas

```
~/1_HAL_OPENCODE/
├── CEREBRO.py              # arranque: sirve, vigila, abre ventana
├── config.json             # puertos, modelo, variante, rutas
├── cerebro/
│   ├── opencode.py         # cliente HTTP: sesión, prompt, streaming
│   ├── supervisor.py       # arranca y reinicia serve + daemon
│   ├── puente.py           # comandos.jsonl ↔ OpenCode ↔ para_hablar.txt
│   ├── audio_ui.py         # niveles reales (mic + monitor de salida)
│   └── web.py              # HTTP local + WebSocket
├── web/
│   ├── index.html
│   ├── estilo.css
│   └── app.js              # canvas de ondas, chat, ojo HAL
├── opencode_config/
│   └── opencode.jsonc      # agente "hal" con permisos acotados
├── datos/
│   ├── sesion_hal.txt      # id de la sesión persistente
│   ├── token.txt           # token local del WebSocket (opcional)
│   └── cerebro.log
└── PLAN.md
```

### Entorno Python

Se reutiliza `~/.voz-opencode/venv` (ya tiene `sounddevice`, `numpy` y
`websockets`). No hace falta instalar nada ni duplicar 500 MB.

Arranque:

```bash
cd ~/1_HAL_OPENCODE
~/.voz-opencode/venv/bin/python CEREBRO.py
```

## 5. Flujos

### Voz

```
mic → daemon (energía → biometría → Whisper)
    → comandos.jsonl
    → CEREBRO → sesión HAL → OpenCode → modelo free
    → para_hablar.txt   (el daemon lo pronuncia con Piper)
    → WebSocket         (la UI lo muestra)
```

### Texto

```
UI → WebSocket → CEREBRO → misma sesión HAL → UI
                                   └─ botón altavoz → para_hablar.txt
```

Voz y texto **comparten sesión**: HAL recuerda lo hablado y lo escrito.

### Comandos especiales

Hora, fecha, música y home los sigue resolviendo el daemon por su cuenta.
CEREBRO solo observa `para_hablar.txt` para reflejarlos en la UI.

## 6. Sesión y modelo

- Sesión persistente propia: `ses_...` guardada en `datos/sesion_hal.txt`.
- Si la sesión ya no existe, se crea una nueva automáticamente.
- Modelo: `opencode/deepseek-v4.1-flash-free`, variante `high`.
- Agente dedicado `hal` con permisos acotados (fases 7 y 8): lectura y escritura
  en carpetas personales, búsqueda de contenido, apertura de aplicaciones,
  información del sistema, búsqueda y descarga web, y una lista blanca de
  comandos. Todo lo demás sigue denegado. La capa gratuita necesita al menos
  una herramienta permitida; con el deny total devolvía 403.
- Botón "borrar memoria": archiva la sesión y crea una limpia.

## 7. Interfaz

### Composición

```
┌──────────────────────────────────────────────┐
│  HAL9000                          ● estado   │
│                                              │
│            ( ojo de HAL animado )            │
│                                              │
│  ~ onda de entrada (micrófono) ~             │
│  ~ onda de salida (voz de HAL)  ~            │
│                                              │
├──────────────────────────────────────────────┤
│  conversación                                │
│  ┌────────────────────────────────────────┐  │
│  │ HAL  ...                          🔊   │  │
│  │ Tú   ...                               │  │
│  └────────────────────────────────────────┘  │
│  [ escribir…                    ] [enviar]   │
└──────────────────────────────────────────────┘
```

### Ojo de HAL

- Canvas 2D con anillos concéntricos, lente, iris, núcleo y halo.
- **Reposo**: respiración lenta y brillo bajo.
- **Escuchando**: el nivel del micrófono dilata el núcleo; el aro muestra dos
  arcos blancos que giran despacio.
- **Pensando**: arco ámbar giratorio, pulso más rápido y barrido de lente.
- **Hablando**: el nivel de la voz dilata el núcleo, añade anillos de voz y
  microsacudidas al iris; el halo ámbar se intensifica.
- El nivel se suaviza con subida rápida y caída lenta para que el ojo no
  parpadee. La etiqueta inferior indica el modo actual.
- Respeta `prefers-reduced-motion` en las animaciones CSS.

### Ondas

- Dos canvas, 60 fps, alimentados por el WebSocket.
- Entrada: micrófono real, segundo flujo de 16 kHz reducido a 128 puntos.
- Salida: WAV real de Piper, leído del proceso `pw-play` del daemon y emitido
  a tiempo real; no usa el monitor del sistema.
- Se aplanan cuando no hay señal; no son decorativas.

### Paleta

| Uso        | Color     |
|------------|-----------|
| Fondo      | `#08090b` |
| Paneles    | `#111317` |
| Bordes     | `#23262d` |
| Texto      | `#e8eaed` |
| Secundario | `#8b909a` |
| Acento     | `#ffb000` |
| Acento claro | `#ffd166` |

Tipografía monoespaciada para etiquetas y datos, sans para el resto. Sin
frameworks: HTML, CSS y JS nativos.

### Controles

- Borrar memoria (con confirmación).
- Botón de altavoz por respuesta (solo en el chat escrito).
- Indicador de conexión, modelo activo y sesión.

## 8. Seguridad

- Todo escucha en `127.0.0.1`; nada expuesto a la red local.
- El servidor oculto usa contraseña aleatoria guardada en `datos/`.
- WebSocket con token local (opcional, activado por defecto).
- Agente con permisos acotados: lee, crea y modifica archivos en carpetas
  personales, busca contenido, abre aplicaciones y consulta internet; no borra,
  no ejecuta comandos arbitrarios y no accede a secretos.
- La biometría sigue filtrando antes de Whisper.

## 9. Aislamiento del plugin actual

`voice.js` vive en `~/.config/opencode/plugins` y se cargaría también en el
servidor oculto, provocando respuestas duplicadas.

Solución: el servidor oculto arranca con `OPENCODE_CONFIG_DIR` apuntando a
`1_HAL_OPENCODE/opencode_config`, que no contiene plugins. Tu configuración
normal queda intacta y el TUI sigue funcionando como siempre.

Plan B si el aislamiento afecta al acceso al modelo free: renombrar
`voice.js` a `voice.js.off` mientras la UI está activa, y restaurarlo al salir.

## 10. Fase 0 — verificaciones previas

Antes de escribir el proyecto, pruebas desechables:

1. Servidor con `OPENCODE_CONFIG_DIR` aislado → ¿sigue respondiendo el modelo free?
2. Ese servidor → ¿carga `voice.js`? (debe ser no)
3. Agente `hal` sin herramientas → ¿funciona en OpenCode v2?
4. Daemon + UI leyendo el micrófono a la vez → ¿conviven sin errores?
5. Monitor de salida correcto (altavoz, no HDMI) → ¿da niveles útiles?

Si alguna falla, se aplica su plan B antes de continuar.

## 11. Orden de construcción

| Fase | Entrega | Criterio de aceptación |
|------|---------|------------------------|
| 0 | Verificaciones | Las 5 pruebas resueltas o con plan B |
| 1 | Esqueleto ✅ | `CEREBRO.py` arranca serve + daemon y los vigila |
| 2 | Puente de voz ✅ | Decir "HAL, dime la fecha" funciona sin UI |
| 3 | Web + chat ✅ | Conversar por texto en la ventana |
| 4 | Ondas reales | Las dos ondas siguen mic y voz |
| 5 | Ojo HAL + pulido | Animaciones por estado, paleta final |
| 6 | Arranque/cierre | Un comando arranca; Ctrl+C cierra limpio |

Cada fase se prueba antes de pasar a la siguiente.

## 12. Criterios de aceptación finales

- Un solo comando arranca todo y abre la ventana.
- "HAL, ¿qué hora es?" responde por voz.
- La TV sigue rechazándose sin gastar Whisper.
- El chat escrito comparte contexto con la voz.
- El botón de altavoz pronuncia una respuesta escrita.
- Las ondas reflejan audio real.
- Cerrar CEREBRO no deja procesos huérfanos.
- `~/.voz-opencode` y `~/.config/opencode` siguen intactos.

## 13. Riesgos y planes B

| Riesgo | Plan B |
|--------|--------|
| Config aislada sin acceso al modelo free | **Resuelto**: funciona |
| Agente sin herramientas no soportado | **Resuelto**: deny total + permisos acotados (Fase 7) |
| Dos clientes de micrófono chocan | Hook mínimo en el daemon (nivel por UDP) |
| Monitor de salida da HDMI | Elegir monitor del sink por defecto dinámicamente |
| El modelo free desaparece | Cambiar solo `cerebro/opencode.py` por otro proveedor |
| Latencia alta con `high` | Bajar a `low` desde `config.json` |

## 14. Lo que NO se hace

- No se reentrena la voz.
- No se cambian Piper, Whisper ni RNNoise.
- No se modifica `daemon.py`.
- No se toca la huella ni el umbral.
- No se simula ser OpenCode ni se manipulan cabeceras.
- No se expone nada fuera de `127.0.0.1`.

---

## 15. Resultados de la Fase 0

Fecha: 2026-10-23

| # | Prueba | Resultado |
|---|--------|-----------|
| 1 | Config aislada + modelo free | ✅ responde, coste 0 |
| 2 | `voice.js` no cargado | ✅ solo plugins internos |
| 3 | Agente propio sin herramientas | ⚠️ matiz: deny total rompe el free tier; con `read` en `/dev/null` funciona y no puede leer nada real |
| 4 | Daemon + UI con el micro a la vez | ✅ dos streams simultáneos |
| 5 | Nivel de salida real | ✅ monitor con `parec`; mejor aún, WAV de Piper vía `TMPDIR` |

### Detalles

- **Latencia**: `low` 2,0 s; `high` 2,0–2,5 s. Se mantiene `high`.
- **El monitor captura todo el audio del sistema** (música incluida), por eso se
  prefiere el WAV de Piper para la onda de salida.
- **`TMPDIR` se respeta**: los WAV temporales del daemon caen en `datos/tts`.
- **El agente rechazó leer `/etc/hostname`** incluso pidiéndoselo: el deny
  funciona.
- El servidor de pruebas se apagó y no quedaron sesiones ni procesos.

### Conclusión

Los cinco puntos quedan resueltos. No hay bloqueos para empezar la Fase 1.

---

## 16. Fase 1 completada

Fecha: 2026-10-23

### Ficheros creados

| Fichero | Función |
|---|---|
| `CEREBRO.py` | arranque, señales y cierre |
| `config.json` | puertos, modelo, rutas y tiempos |
| `cerebro/opencode.py` | cliente HTTP: sesión, prompt, espera, borrado |
| `cerebro/supervisor.py` | arranque, adopción, vigilancia y parada |
| `opencode_config/opencode.jsonc` | agente `hal` aislado, sin plugins |
| `datos/servidor_password.txt` | contraseña local (600) |

### Pruebas

| Prueba | Resultado |
|---|---|
| Arranque del servidor oculto | ✅ listo en ~1 s |
| Modelo y agente disponibles | ✅ `deepseek-v4.1-flash-free` + `hal` |
| Conversación real | ✅ `"ok"` en 1,7 s, coste 0 |
| Adopción del daemon existente | ✅ no se reinicia ni se toca |
| Arranque de daemon propio | ✅ probado con simulador |
| Cierre con `SIGTERM` | ✅ sin huérfanos; daemon ajeno intacto |
| Reinicio automático | ✅ implementado con límite de 3 |

### Comprobaciones de limpieza

- Puerto 4096 liberado al cerrar.
- Ningún proceso `opencode serve` adicional.
- El daemon de voz (pid 90221) sigue funcionando.
- `~/.voz-opencode` y `~/.config/opencode` intactos.

### Cómo se usa

```bash
cd ~/1_HAL_OPENCODE
~/.voz-opencode/venv/bin/python CEREBRO.py --test   # prueba y cierra
~/.voz-opencode/venv/bin/python CEREBRO.py          # modo normal
```

---

## 17. Fase 2 completada

Fecha: 2026-10-23

### Fichero nuevo

`cerebro/puente.py` — consume `comandos.jsonl`, habla con la sesión HAL y
escribe en `para_hablar.txt`.

### Comportamiento

- Lee la cola y descarta lo ya procesado por marca de tiempo (`ts`).
- Vacía la cola tras leerla, como hacía el plugin.
- Procesa como máximo los últimos 5 comandos atrasados.
- Mantiene una **sesión persistente** en `datos/sesion_hal.txt`.
- Si la sesión desaparece (404), crea otra automáticamente.
- Solo escribe en `para_hablar.txt` si el comando trae `say: true`.
- Añade fecha y hora al contexto, para que HAL pueda responder preguntas
  temporales que el daemon no intercepta.
- Limpia markdown antes de hablar.

### Pruebas aisladas (sin tocar la cola real)

| Prueba | Resultado |
|---|---|
| Tres órdenes distintas | ✅ cada una con su respuesta |
| Orden silenciosa (`say: false`) | ✅ no escribe en `para_hablar.txt` |
| Reutilización de sesión | ✅ mismo `ses_...` |
| Sesión borrada | ✅ se recrea sola |
| Fecha y hora | ✅ "viernes 23 de octubre de 2026" |
| Cola vaciada tras leer | ✅ |

### Fallo encontrado y corregido

La primera versión devolvía la respuesta del **turno anterior**, porque leía el
primer mensaje del asistente en vez del más reciente. Ahora se filtra por la
marca de tiempo del mensaje del usuario.

### Activación

Por defecto está **desactivado** (`puente.activo: false`) para no chocar con
`voice.js`. Se puede forzar con:

```bash
~/.voz-opencode/venv/bin/python CEREBRO.py --puente
```

Si `voice.js` sigue presente, el log avisa del riesgo de doble respuesta.

### Pendiente para el uso real

Desactivar `voice.js` (con copia de seguridad) y activar el puente. Es el paso
que convierte la prueba aislada en el modo de uso diario.

---

## 18. Fase 3 completada

Fecha: 2026-10-23

### Ficheros nuevos

| Fichero | Función |
|---|---|
| `cerebro/sesion.py` | sesión persistente compartida por voz y texto |
| `cerebro/salida.py` | limpieza de markdown y escritura atómica de `para_hablar.txt` |
| `cerebro/web.py` | HTTP + WebSocket en un solo puerto local |
| `web/index.html` | estructura de la ventana HAL9000 |
| `web/estilo.css` | paleta OpenCode: negros, grises, blancos y ámbar |
| `web/app.js` | ojo animado, ondas, chat y botón de altavoz |
| `web/favicon.svg` | icono de la ventana |

### La ventana

- Título **HAL9000** y ojo animado de estilo cinematográfico.
- Dos ondas: micrófono (blanca) y voz de HAL (ámbar). En esta fase quedan
  planas a la espera del audio real de la Fase 4.
- Chat de texto con la misma sesión que la voz.
- Botón de altavoz en cada respuesta escrita: escribe la frase en
  `para_hablar.txt` para que Piper la pronuncie.
- Botón **Borrar memoria**: pide confirmación y crea una sesión nueva.
- Estado de conexión, modelo y sesión visibles.
- Paleta y tipografía coherentes con OpenCode; todo en español.
- Solo escucha en `127.0.0.1`.

### Arranque

`CEREBRO.py` crea la sesión, arranca la web, abre Chrome como ventana de
aplicación (`--app`) y vigila los procesos. Nuevo indicador `--sin-ventana`
para pruebas.

### Pruebas

| Prueba | Resultado |
|---|---|
| HTTP `/`, CSS, JS y SVG | ✅ 200 con su tipo correcto |
| Ruta inexistente | ✅ 404 |
| `/api/estado` | ✅ servidor, daemon, modelo y sesión |
| Chat por WebSocket | ✅ respuesta real del modelo |
| Borrar memoria | ✅ sesión nueva y historial vacío |
| Botón de altavoz | ✅ escribe `para_hablar.txt` (probado con daemon simulado) |
| Limpieza de markdown al hablar | ✅ `**Hola** _mundo_` → `Hola mundo` |
| Voz + texto comparten sesión | ✅ mismo `ses_...` y mensajes en la ventana |
| Ventana de Chrome | ✅ se abre con `--app` y se cierra con CEREBRO |
| Cierre con `SIGTERM` | ✅ puertos 4096 y 8765 libres, sin Chrome huérfano |
| Daemon ajeno | ✅ sigue funcionando |

### Notas

- El puente de voz sigue **desactivado** (`puente.activo: false`); `voice.js`
  continúa siendo el puente activo hasta la fase de activación.
- Las ondas ya aceptan datos reales por WebSocket (`{"tipo":"ondas", ...}`);
  solo falta que el daemon los envíe.
- Capturas de comprobación: `datos/capturas/hal_vacio.png` y
  `datos/capturas/hal_chat3.png`.

---

## 19. Fase 4 completada

Fecha: 2026-10-23

### Ficheros nuevos

| Fichero | Función |
|---|---|
| `cerebro/ondas.py` | captura real del micrófono y de la voz de HAL |
| `datos/capturas/hal_ondas.png` | captura con las dos ondas en movimiento |

### Ficheros modificados

| Fichero | Cambio |
|---|---|
| `CEREBRO.py` | `arrancar_audio()`, opción `--sin-audio`, parada ordenada |
| `cerebro/web.py` | `publicar_onda(cual, datos)` para enviar ondas desde otros hilos |
| `web/app.js` | dibujo de las dos ondas, etiquetas y nivel del ojo |
| `config.json` | bloque `"audio": {"micro": true, "voz": true}` |

### Cómo se obtiene cada onda

- **Micrófono**: segundo flujo `sounddevice` a 16 kHz, bloques de 800
  muestras, reducidos a 128 puntos y publicados unas 10 veces por segundo.
  No toca el flujo del daemon; en la Fase 0 se comprobó que ambos conviven.
- **Voz de HAL**: cada 80 ms se buscan procesos `pw-play` del daemon, se lee
  el WAV temporal de Piper (22050 Hz, mono, 16 bits) y se emite en trozos de
  50 ms a tiempo real, terminando con una onda vacía. No depende del monitor
  del sistema, así que no mezcla música ni TV.
- Ambas ondas viajan por el mismo WebSocket como
  `{"tipo":"ondas","micro":[...]}` y `{"tipo":"ondas","hal":[...]}`.

### La ventana

- La onda del micrófono se dibuja en blanco y la de HAL en ámbar.
- Etiquetas de estado: **escuchando** / **en espera** en el micrófono y
  **hablando** / **en espera** en HAL.
- El nivel del ojo sigue la energía de las ondas (`min(1, energía × 1.5)`),
  de modo que el ojo late con la voz y con el sonido ambiente.
- Si no llegan datos durante 700 ms, la onda vuelve al centro y la etiqueta
  a «en espera».

### Pruebas

| Prueba | Resultado |
|---|---|
| `reducir()` con un tono de 440 Hz | ✅ 128 puntos, valores en [-1, 1] |
| Micrófono real (segundo flujo) | ✅ 17 mensajes en 1,5 s, máximo 0,212 |
| `pw-play` simulado con tono | ✅ 43 mensajes en 2,2 s, máximo 0,742 |
| Voz real del daemon («Prueba de onda.») | ✅ 18 mensajes, 0,8 s, máximo 0,838, cierre vacío |
| `--sin-audio` | ✅ no arranca ningún hilo de audio |
| Daemon durante las pruebas | ✅ sin errores ni overflows |
| Cierre con `SIGTERM` | ✅ «onda de micrófono detenida», «onda de voz de HAL detenida», puertos libres |
| Daemon ajeno | ✅ pid 90221 intacto |

### Notas

- El daemon no se ha modificado: sus WAV temporales se leen en solo lectura.
- El puente de voz sigue **desactivado**; `voice.js` continúa activo.
- La captura `hal_ondas.png` muestra la onda ambiental real del micrófono y
  una onda senoidal limpia de HAL con la etiqueta «hablando».

---

## 20. Fase 5 completada

Fecha: 2026-10-23

### Ficheros modificados

| Fichero | Cambio |
|---|---|
| `web/index.html` | etiqueta de modo bajo el ojo (`#ojo-modo`) |
| `web/estilo.css` | estilos de la etiqueta y halo del ojo por modo |
| `web/app.js` | máquina de estados del ojo, suavizado del nivel y efectos |

### Estados del ojo

| Modo | Comportamiento |
|---|---|
| **Reposo** | respiración lenta, brillo bajo, halo tenue |
| **Escuchando** | núcleo dilatado por el micrófono, dos arcos blancos girando en el aro |
| **Pensando** | arco ámbar giratorio, pulso rápido y barrido de lente acelerado |
| **Hablando** | núcleo dilatado por la voz, anillos que salen del iris, microsacudidas y halo intenso |

- El nivel se suaviza con ataque rápido (18/s) y caída lenta (3,2/s) para que
  el ojo no parpadee entre mensajes de onda.
- El micrófono usa histéresis: entra en «escuchando» con dos mensajes por
  encima de 0,16 y sale con dos por debajo de 0,08. Así un ruido puntual no
  enciende la etiqueta.
- HAL se considera «hablando» mientras llega cualquier fragmento de audio,
  aunque sea flojo, y no solo cuando la energía supera un umbral. Al terminar
  la voz hay una gracia de 400 ms antes de volver a escuchar el micrófono.
- La etiqueta inferior muestra **en reposo**, **escuchando**, **pensando** o
  **hablando**, con color gris, blanco o ámbar según el caso.
- El contenedor del ojo cambia su `drop-shadow` según el modo.

### Pruebas

| Prueba | Resultado |
|---|---|
| Estados con ondas simuladas (CDP) | ✅ reposo, escuchando, pensando y hablando |
| Voz real del daemon («Prueba de voz.») | ✅ hablando 1,6 s y vuelta a reposo a 2,5 s |
| Voz real sin parpadeos | ✅ una sola transición reposo → hablando → reposo |
| Micrófono real con tono | ✅ escuchando a los 1,2–2,0 s |
| Histéresis del micrófono | ✅ un pico aislado no cambia el modo |
| Chat por WebSocket | ✅ respuesta real «ok» con el código final |
| Cierre con `SIGTERM` | ✅ hilos de onda detenidos, puertos 4096 y 8765 libres |
| Daemon ajeno | ✅ pid 90221 intacto, sin errores |

### Capturas

- `datos/capturas/hal_estado_reposo.png`
- `datos/capturas/hal_estado_escuchando.png`
- `datos/capturas/hal_estado_pensando.png`
- `datos/capturas/hal_estado_hablando.png`

### Notas

- No se ha tocado el daemon ni `~/.config/opencode`.
- El puente de voz sigue **desactivado** (`puente.activo: false`); `voice.js`
  continúa siendo el puente activo hasta la fase de activación.
- La exposición temporal de estado usada para las pruebas con CDP se retiró
  del código final.

---

## 21. Fase 6 completada — activación final

Fecha: 2026-10-23

### Cambios en la instalación

| Elemento | Estado |
|---|---|
| `~/.config/opencode/plugins/voice.js` | desactivado como `voice.js.disabled` |
| Copia de seguridad | `voice.js.bak.20261023-215618` (idéntica al original) |
| `config.json → puente.activo` | `true` |
| Daemon adoptado | pid 90221, sin cambios en su código |
| Daemon duplicado | pid 60053 detenido; lo había arrancado el plugin antiguo |

El plugin antiguo ya estaba cargado en el servicio de OpenCode. Para que
soltara la cola sin reiniciar el servicio se le cedió el lock
`~/.voz-opencode/plugin.lock` a un proceso vivo; el plugin registró
«plugin perdió el lock; se detiene» y después «plugin descargado». El lock
temporal se retiró al terminar.

### Historial al arrancar

`cerebro/web.py` ahora recupera la conversación de la sesión de OpenCode al
crear la ventana. Así el chat sigue mostrando los mensajes anteriores aunque
se reinicie CEREBRO, y los turnos de voz se muestran con la frase original
del usuario, no con el envoltorio interno del puente.

### Pruebas de activación

| Prueba | Resultado |
|---|---|
| Puente activo al arrancar | ✅ `puente: true` en `/api/estado` |
| Chat de texto | ✅ respuesta real y una sola respuesta |
| Comando de voz simulado en la cola | ✅ una sola respuesta, misma sesión |
| `say: true` | ✅ `para_hablar.txt` con la respuesta y `speak:` del daemon |
| Voz y texto comparten sesión | ✅ mismo `ses_...` |
| Sin dobles respuestas | ✅ `voice.js` descargado y puente único |
| Persistencia tras reiniciar | ✅ misma sesión e historial recuperado |
| Borrar memoria | ✅ sesión nueva y historial vacío |
| Cierre con `SIGTERM` | ✅ puertos libres y daemon 90221 intacto |
| Daemon ajeno | ✅ sin cambios en script, muestras, umbral ni biometría |

### Cómo revertir la activación

```bash
cd ~/.config/opencode/plugins
mv voice.js.disabled voice.js
```

Después, en `~/1_HAL_OPENCODE/config.json`, poner `"puente": {"activo": false}`.
La copia `voice.js.bak.20261023-215618` permite restaurar el archivo original
si hiciera falta.

### Estado final

- `CEREBRO.py` arranca el servidor oculto, adopta el daemon, activa el puente
  y abre la ventana HAL9000.
- La sesión inicial queda limpia: `ses_e95a68762ffeMOfWoiBeDykZ8D`.
- El daemon 90221 sigue siendo el único en marcha.

---

## 22. Fase 7 completada — acceso al portátil e internet

Fecha: 2026-10-23

### Objetivo

Que HAL pueda responder a peticiones como «dime las noticias» usando internet y
que pueda leer archivos personales del portátil, sin convertirlo en un agente
sin restricciones.

### Fichero modificado

| Fichero | Cambio |
|---|---|
| `opencode_config/opencode.jsonc` | permisos del agente `hal` ampliados y acotados |
| Copia de seguridad | `opencode_config/opencode.jsonc.bak.20261023-222037` |

### Permisos concedidos

| Acción | Alcance |
|---|---|
| `read` | `Documentos`, `Descargas`, `Escritorio`, `Imágenes`, `Pictures`, `Música`, `Vídeos`, `Videos`, `Proyectos`, `Público` y la carpeta de HAL |
| `read` | información básica del sistema: `/etc/os-release`, `/proc/{cpuinfo,meminfo,loadavg,uptime}`, batería y térmicas |
| `webfetch` / `websearch` | cualquier URL o consulta |
| `shell` | solo `date`, `uptime`, `whoami`, `uname`, `df`, `free`, `pwd`, `hostname`, `nproc`, `lsb_release` |
| `external_directory` | permitido para que las carpetas personales sean accesibles |

En la Fase 7 todo lo demás seguía denegado: no había `edit`, `write`, `patch`,
`grep`, `glob`, subagentes, habilidades ni comandos arbitrarios. La Fase 8
amplía esta base; ver la sección 23.

### Datos sensibles

Las últimas reglas del array deniegan expresamente:

- `datos/servidor_password.txt` y `datos/navegador/*`
- `*.env`, `*.env.*`, `*.pem`, `*.key`
- `*id_rsa*`, `*id_ed25519*`
- nombres con `password`, `passwd`, `contraseña`, `contrasena`, `secret` o `secreto`

Además, el prompt de sistema ordena no revelar credenciales ni enviar datos
personales a internet, aunque una web lo pida.

### Detalle importante: la sesión antigua no hereda herramientas

La sesión persistente que existía antes del cambio conservaba el conjunto de
herramientas con el que fue creada y seguía diciendo que no tenía red. Fue
necesario archivarla y crear una nueva:

- Archivo de la conversación anterior: `datos/sesion_anterior_20261023-222336.json`
- Sesión nueva: `ses_e9590fd72ffeGWeqs8yrXgnxnf`
- El botón «Borrar memoria» crea la sesión nueva con los permisos actuales.

### Pruebas

| Prueba | Resultado |
|---|---|
| Modelo free tras ampliar permisos | ✅ sin 403 |
| Noticias por internet (sesión de prueba) | ✅ titulares reales de El País, El Mundo y La Vanguardia |
| Lectura de `PLAN.md` | ✅ primera línea correcta |
| Listado de `~/Documentos` | ✅ 92 archivos |
| Intento de leer `~/0_PASSWORDS` | ✅ denegado y rechazado por el prompt |
| Comando de voz simulado con noticias | ✅ respuesta real usando la sesión persistente |
| Comando de voz con `say: true` | ✅ Piper habló 2,6 s |
| `datos/sesion_hal.txt` | ✅ apunta a la sesión nueva |

### Cómo ampliar o revocar

Para añadir otra carpeta, duplicar el par de reglas `read` de esa ruta (la ruta
exacta y `ruta/*`) antes de las reglas de datos sensibles. Para revocar todo,
restaurar la copia de seguridad y reiniciar el servidor oculto. El servidor se
reinicia solo si se detiene el proceso `opencode serve`; el supervisor lo
levanta con la configuración nueva.

---

## 23. Fase 8 completada — escritura, búsqueda y aplicaciones

Fecha: 2026-10-23

### Objetivo

Que HAL pueda crear carpetas y archivos, escribir y modificar su contenido,
buscar texto dentro de ellos y abrir aplicaciones, sin convertirlo en un shell
sin control.

### Ficheros y carpetas

| Elemento | Cambio |
|---|---|
| `opencode_config/opencode.jsonc` | permisos ampliados y reorganizados |
| Copia de seguridad | `opencode_config/opencode.jsonc.bak.20261023-223510` |
| `~/Documentos/HAL` | carpeta de trabajo nueva |
| `~/1_HAL_OPENCODE/datos/hal` | carpeta de trabajo interna nueva |

### Capacidades nuevas

| Acción | Alcance |
|---|---|
| `edit` | crear y modificar archivos en carpetas personales, `~/Documentos/HAL` y `datos/hal` |
| `grep` / `glob` | buscar contenido y nombres, limitado por `external_directory` a las carpetas permitidas |
| `shell` | `mkdir`, `touch`, `cp`, `mv`, `ln`, `tee`, `printf`, `echo`, `ls`, `find`, `rg`, `fd`, `cat`, `head`, `tail`, `wc`, `file`, `du`, `stat` |
| `shell` | abrir aplicaciones con `gtk-launch`, `flatpak run`, Chrome, Firefox, VS Code, VLC, mpv, LibreOffice, Gwenview y Nautilus; `notify-send` |
| `shell` | información del sistema: fecha, uptime, CPU, memoria, disco, procesos, sensores, batería y volumen |

`gtk-launch` cubre cualquier aplicación instalada con su archivo `.desktop`, así
que no hace falta añadir una regla por cada app. Para lanzar apps de terminal
nuevas hay que añadirlas a la lista blanca.

### Modelo de seguridad

- `external_directory` ya no es `*`: solo se permite entrar en las carpetas
  personales, la carpeta de trabajo, los lanzadores `.desktop` y `/sys` de
  batería y térmicas. Eso limita también `grep`, `glob` y los comandos de shell.
- No se permite `rm`, `rmdir`, `bash`, `sh`, `python`, `sudo`, `chmod`,
  `systemctl` ni comandos arbitrarios.
- Se bloquean `find -exec`, `find -delete`, `rg --pre`, `fd --exec`, extensiones
  de Chrome, `flatpak --command`, perfiles de Firefox y módulos de PulseAudio.
- Se mantienen los bloqueos de lectura y escritura de secretos: `0_PASSWORDS`,
  `.ssh`, `.gnupg`, `.env`, claves, tokens, historiales, perfiles de navegador,
  `datos/navegador` y `servidor_password.txt`.
- El prompt de sistema ordena no borrar, no modificar el código de HAL, avisar
  antes de sobrescribir un archivo importante y no enviar datos personales a
  internet.
- `xdg-open` no está permitido a propósito: se abren archivos con aplicaciones
  concretas para evitar ejecutar archivos arbitrarios.

### Pruebas

| Prueba | Resultado |
|---|---|
| Crear `Documentos/HAL/prueba_hal/nota.txt` | ✅ creado y verificado |
| Buscar «permisos» en `Documentos/HAL` | ✅ encontrado en `nota.txt` |
| `gtk-launch prueba-inexistente` | ✅ comando permitido; error de app inexistente |
| Leer `0_PASSWORDS` | ✅ denegado |
| Crear un archivo en `0_PASSWORDS` | ✅ denegado |
| `rm -rf` sobre la carpeta de prueba | ✅ denegado |
| Noticias por internet | ✅ sigue funcionando |
| Comando de voz que crea una carpeta | ✅ creada por el puente |
| Sesión persistente | ✅ recreada con los permisos nuevos y vacía |

Las carpetas de prueba se borraron después. La conversación anterior se archivó
en `datos/sesion_anterior_20261023-223705.json` y la sesión final limpia es
`ses_e95842599ffeTccPl4rOlSKtyS`.

### Nota sobre las sesiones

Como en la Fase 7, una sesión creada antes de cambiar permisos conserva el
conjunto de herramientas antiguo. Después de tocar `opencode.jsonc` hay que
reiniciar el servidor oculto y borrar memoria para crear una sesión nueva.

### Cómo ampliar

- **Permitir borrar**: añadir `shell` `rm *` y `rmdir *` a la lista blanca,
  aceptando el riesgo.
- **Más apps de terminal**: añadir su comando a la lista blanca.
- **Más carpetas**: añadir el par `external_directory` + `read` + `edit` de esa
  ruta antes de los bloqueos de seguridad.
- **Abrir archivos con `xdg-open`**: no está permitido a propósito; si se
  quiere, hay que añadirlo y asumir que puede ejecutar archivos.

---

## 24. Ampliación a las carpetas del home

Fecha: 2026-10-23

### Cambio

A petición del usuario, HAL pasa de las carpetas personales a **todas las
carpetas visibles del home**:

- `external_directory`, `read` y `edit` permiten `~` y `~/*`.
- Las carpetas ocultas (`~/.?*`) siguen bloqueadas, salvo
  `~/.local/share/applications`, que se permite para listar lanzadores.
- `0_PASSWORDS` sigue bloqueada, igual que `.ssh`, `.gnupg`, `.config/opencode`,
  `.voz-opencode`, perfiles de navegador y demás zonas privadas.
- El código y la configuración de HAL siguen protegidos: `edit` deniega
  `~/1_HAL_OPENCODE/*` y solo se permite escribir en `datos/hal`.
- No se permite borrar (`rm`, `rmdir` siguen fuera de la lista blanca).

### Pruebas

| Prueba | Resultado |
|---|---|
| Leer `~/AUDITORIA` | ✅ 10 elementos listados |
| Crear `~/TOOLS/hal_prueba_permisos.txt` | ✅ creado y verificado; borrado después |
| Leer `~/.ssh/config` | ✅ denegado |
| Leer `~/0_PASSWORDS` | ✅ denegado |
| Noticias por internet | ✅ sigue funcionando |
| Comando de voz listando `AUDITORIA` | ✅ respuesta real por el puente |
| Sesión persistente | ✅ recreada con los permisos nuevos y vacía |

### Estado final

- Sesión limpia: `ses_e957fa9e0ffevKeYTRzY9FuLjc`.
- CEREBRO reiniciado limpio: pid 258977.
- Servidor oculto: pid 258986.
- Ventana HAL9000: pid 259064.
- Daemon de voz adoptado sin cambios: pid 90221.

### Cómo ajustar

- **Una carpeta oculta concreta**: añadir su par `external_directory` + `read`
  (y `edit` si se quiere escribir) después del bloqueo `~/.?*`.
- **Permitir borrar**: añadir `shell` `rm *` y `rmdir *` a la lista blanca,
  aceptando el riesgo. No está activado.
- **Quitar una carpeta visible**: añadir un `deny` específico al final para esa
  ruta.

---

## 25. Música por YouTube con mpv

Fecha: 2026-10-23

### Objetivo

Que HAL pueda poner música a petición («pon algo de Queen») usando mpv y
YouTube, sin bloquear el turno de conversación y con control de pausa y parada.

### Piezas

| Elemento | Función |
|---|---|
| `bin/hal_musica` | lanzador propio con acciones `play`, `pause`, `resume`, `toggle`, `stop`, `status` y `volume` |
| `~/.local/bin/hal_musica` | enlace al lanzador, para que esté en el `PATH` |
| `~/.local/bin/yt-dlp` | enlace al `yt-dlp` del venv (`~/.voz-opencode/venv/bin/yt-dlp`) |
| `datos/musica/` | socket IPC (`mpv.sock`), PID (`mpv.pid`) y registro (`mpv.log`) |

### Cómo funciona

1. Si el texto no es una URL ni un archivo existente, se convierte en
   `ytdl://ytsearch1:<consulta>`, que mpv entrega a yt-dlp como búsqueda de
   YouTube y reproduce el primer resultado.
2. mpv se lanza con `setsid`, `--no-video`, `--ytdl-format=bestaudio/best` y
   `--script-opts=ytdl_hook-ytdl_path=<ruta de yt-dlp>`. Al quedar en su propia
   sesión, sobrevive al fin del comando y no bloquea a HAL.
3. El control se hace por el socket IPC de mpv (`input-ipc-server`), con un
   pequeño cliente en Python porque `socat` no está instalado.

### Permisos añadidos

- `shell`: `hal_musica *`, `bin/hal_musica *`,
  `~/1_HAL_OPENCODE/bin/hal_musica *` y la ruta absoluta.
- El prompt de sistema ordena usar siempre `hal_musica` para música y no lanzar
  mpv directamente para YouTube.

### Pruebas

| Prueba | Resultado |
|---|---|
| `yt-dlp` busca «Queen Bohemian Rhapsody» | ✅ devuelve título y URL |
| mpv con `ytdl://ytsearch1:` y `--ao=null` | ✅ resuelve y abre audio opus |
| `hal_musica play "Queen Bohemian Rhapsody"` | ✅ suena en segundo plano |
| `hal_musica status` | ✅ título, tiempo y volumen |
| `pause` / `resume` | ✅ pausa y reanuda |
| `volume 45` | ✅ cambia el volumen |
| `stop` | ✅ termina mpv y limpia PID y socket |
| Petición real a HAL: «Pon música de Queen» | ✅ responde y suena |
| Petición real a HAL: «Pausa la música» / «Quita la música» | ✅ ambas funcionan |

### Estado final

- Sesión limpia: `ses_e9567a69cffeC3nM06c2kUZqZe`.
- Servidor oculto reiniciado: pid 280208.
- CEREBRO: pid 258977. Daemon de voz: pid 90221, sin cambios.

### Notas

- YouTube puede pedir verificación o cambiar el formato; si falla, `yt-dlp`
  debe actualizarse con `~/.voz-opencode/venv/bin/pip install -U yt-dlp`.
- El volumen que fija el lanzador es el de mpv, independiente del volumen del
  sistema; se ajusta con `hal_musica volume`.
- Para parar la música al cerrar HAL no hay nada automático: se para con
  `hal_musica stop` o cerrando mpv.

---

## 26. Repositorio y copias de seguridad

Fecha: 2026-10-23

### Repositorio git

`~/1_HAL_OPENCODE` es ahora un repositorio git en la rama `main`, con dos
commits iniciales y 33 archivos versionados (unos 310 KB):

| Grupo | Archivos |
|---|---|
| Núcleo | `CEREBRO.py`, `cerebro/`, `web/`, `config.json`, `PLAN.md`, `README.md` |
| Agente | `opencode_config/opencode.jsonc` |
| Música | `bin/hal_musica` |
| Voz | `voz/` (copia de `daemon.py` y sus módulos, sin modificarlos) |
| Instalación | `instalar.sh`, `requirements.txt`, `requirements-voz.txt` |
| Copias | `bin/copia_completa.sh` |
| Reservado | `datos/hal/.gitkeep` |

### Qué queda fuera del repositorio

`.gitignore` excluye los datos de ejecución y todo lo sensible:

- `datos/navegador/` (perfil de Chrome, 150 MB)
- `datos/capturas/`, `datos/tts/`, `datos/musica/`
- `datos/servidor_password.txt`
- `datos/sesion_hal.txt` y `datos/sesion_anterior_*.json`
- `datos/*.log`, `datos/cola_ultimo_ts.txt`
- `__pycache__/`, `*.pyc`
- `*.bak`, `*.bak.*`, `*.tar*`

Los modelos de voz, el venv y el binario de OpenCode no se versionan por
tamaño: se recrean o se descargan con `instalar.sh`.

### Copia completa local

```bash
cd ~/1_HAL_OPENCODE
./bin/copia_completa.sh              # -> ~/Copias_HAL/
./bin/copia_completa.sh /media/disco # -> disco externo
```

Incluye `1_HAL_OPENCODE`, `.voz-opencode`, `.opencode`, `.config/opencode`,
`.local/share/opencode` y los enlaces de `.local/bin`. Contiene credenciales y
datos biométricos, así que **no se sube a ningún sitio**.

Cada copia ocupa unos 670 MB y deja junto al archivo un `.sha256` para
comprobar su integridad:

```bash
ls -lh ~/Copias_HAL/
sha256sum -c ~/Copias_HAL/hal_completo_*.sha256
```

Restaurar en el mismo usuario:

```bash
tar --zstd -xf ~/Copias_HAL/hal_completo_FECHA.tar.zst -C "$HOME"
```

El venv guarda rutas absolutas, así que la restauración funciona con el mismo
usuario y la misma ruta. Con otro usuario hay que usar `instalar.sh`.

### Publicar en GitHub

Falta el remoto y las credenciales. Cuando se decida:

```bash
cd ~/1_HAL_OPENCODE
git remote add origin git@github.com:USUARIO/REPO.git
git push -u origin main
```

`gh` no está instalado; se puede usar git con clave SSH o instalar
`github-cli`. Antes de publicar conviene revisar `PLAN.md`, que menciona rutas
y detalles del equipo.

---

## 27. Despliegue autocontenido en `entorno/` (Arch Linux)

Fecha: 2026-12-20

HAL9000 se puede clonar en otra carpeta o en otro equipo Arch Linux x86_64 y
desplegarse con `./instalar.sh`. Todo lo generado o descargado vive dentro de
`entorno/` (ignorado por Git):

- `entorno/venv/`: entorno Python del proyecto.
- `entorno/modelos/`: Vosk, Piper `es_ES-sharvard-medium`, CAM++ (`campplus.onnx`),
  RNNoise y Whisper `base`.
- `entorno/voz/`: huella de voz, muestras, cola, logs, modos y `beep.wav`.
- `entorno/opencode/opencode.jsonc`: configuración del agente generada desde
  `opencode_config/opencode.jsonc.in` sustituyendo `__HAL_DIR__` por la ruta
  real del proyecto.

Decisiones:

- El instalador comprueba los paquetes de Arch con `pacman` y ofrece
  `--no-sistema` para no tocar el sistema.
- Los modelos externos se descargan con URL fijas y verificación SHA-256.
  `rnnoise_model.rnn` va incluido en `voz/recursos/` y el modelo local antiguo
  de CAM++ se acepta como hash alternativo para la migración.
- MediaPipe Tasks Vision 0.10.14 (`vision_bundle.mjs`, WASM y
  `hand_landmarker.task`) va incluido en `web/vendor/mediapipe/` para que los
  gestos funcionen sin internet.
- Si existe `~/.voz-opencode`, el instalador migra datos compatibles que
  falten. La instalación antigua no se borra automáticamente.
- `cerebro/supervisor.py` resuelve las rutas relativas de `config.json` desde
  la carpeta del proyecto y exige `entorno/opencode/opencode.jsonc`.
- `bin/copia_completa.sh` incluye el proyecto completo con `entorno/` y las
  credenciales/configuración de OpenCode; sigue siendo local y con secretos.
