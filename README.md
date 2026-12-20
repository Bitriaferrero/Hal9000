# HAL9000 — asistente de voz local

Asistente de voz que corre en tu equipo: escucha por micrófono, responde con
voz y texto, y usa un agente local de OpenCode para leer y escribir archivos,
buscar contenido, abrir aplicaciones, consultar internet, poner música y
controlar la interfaz con gestos de la mano.

Todo escucha solo en `127.0.0.1`. No hay servicios expuestos a la red.

## Instalación en Arch Linux (un solo comando)

Requisitos:

- Arch Linux x86_64 con PipeWire (`pipewire-audio` y `wireplumber`).
- Python 3.10 o superior (el instalador crea el entorno en `entorno/venv`).
- Micrófono y altavoces.
- **OpenCode** instalado aparte en `~/.opencode/bin/opencode` y autenticado
  con el proveedor del modelo (por defecto `opencode`, definido en
  `config.json`). Es el único componente externo que no instala HAL.
- Chrome/Chromium es opcional: sin él, la interfaz se abre en el navegador.

Clona o copia la carpeta del proyecto en cualquier sitio y ejecuta:

```bash
cd ~/1_HAL_OPENCODE
./instalar.sh
```

El instalador:

1. Comprueba e instala con `pacman` los paquetes del sistema necesarios
   (`python`, `python-pip`, `mpv`, `ffmpeg`, `pipewire-audio`, `wireplumber`,
   `grim`, `zstd`, `curl`, `unzip`, `portaudio`). Con `--no-sistema` solo avisa
   y muestra el comando para instalarlos tú.
2. Crea `entorno/venv` e instala `requirements.txt` y `requirements-voz.txt`.
3. Descarga Whisper `base` dentro de `entorno/modelos/whisper`.
4. Si existe una instalación antigua en `~/.voz-opencode`, migra los modelos
   compatibles, la huella de voz y las muestras que falten.
5. Descarga los modelos de voz en `entorno/modelos` y verifica su SHA-256.
   RNNoise y MediaPipe ya vienen incluidos en el repositorio.
6. Genera `entorno/opencode/opencode.jsonc` a partir de la plantilla
   `opencode_config/opencode.jsonc.in`, sustituyendo su ruta real. Así los
   permisos del agente funcionan aunque el proyecto esté en otra carpeta.
7. Genera `datos/servidor_password.txt` si no existe y crea los lanzadores
   `~/.local/bin/hal_musica` y `~/.local/bin/yt-dlp`.

Opciones: `./instalar.sh --no-sistema` y `./instalar.sh --ayuda`.

### Todo el estado en `entorno/`

Las carpetas generadas o descargadas viven dentro del proyecto y están
ignoradas por Git (`entorno/`):

```
1_HAL_OPENCODE/
├── CEREBRO.py              punto de entrada: servidor, daemon, web y ventana
├── arrancar.sh             lanzador con entorno/venv
├── instalar.sh             instalación en un solo directorio (Arch)
├── config.json             puertos, modelo, audio y tiempos
├── cerebro/                supervisor, puente, cliente OpenCode, web y ondas
├── web/                    interfaz HAL9000 (ojo, ondas, temas, gestos)
│   └── vendor/mediapipe/   MediaPipe 0.10.14 y modelo de manos incluidos
├── bin/
│   ├── hal_musica          reproductor mpv + yt-dlp con pausa y parada
│   └── copia_completa.sh   copia local de proyecto + entorno + secretos
├── voz/                    daemon de voz y módulos de biometría
│   └── recursos/           rnnoise_model.rnn incluido
├── opencode_config/
│   └── opencode.jsonc.in   plantilla de configuración del agente `hal`
├── datos/                  estado en ejecución (ignorado salvo hal/.gitkeep)
├── entorno/                GENERADO E IGNORADO por Git
│   ├── venv/               entorno Python
│   ├── modelos/            Vosk, Piper, CAM++, RNNoise, Whisper
│   ├── voz/                huella, muestras, cola, logs y beep
│   └── opencode/           opencode.jsonc generado con la ruta real
├── requirements.txt        dependencias de HAL
├── requirements-voz.txt    dependencias del daemon de voz
├── COMANDOS.TXT            ejemplos de órdenes por voz y por texto
├── LEEME.TXT               cómo subir el repositorio a GitHub
└── PLAN.md                 historial de fases y decisiones
```

La variable `HAL_ENTORNO` permite usar otro directorio de entorno (útil para
pruebas): `HAL_ENTORNO=/tmp/prueba ./arrancar.sh`.

### Modelos descargados

| Modelo | Destino | Tamaño aprox. |
|---|---|---|
| `vosk-model-small-es-0.42` | `entorno/modelos/` | 58 MB |
| `es_ES-sharvard-medium.onnx` y `.json` | `entorno/modelos/` | 74 MB |
| `campplus.onnx` | `entorno/modelos/` | 27 MB |
| `rnnoise_model.rnn` | `entorno/modelos/` | 296 KB (incluido) |
| Whisper `base` | `entorno/modelos/whisper/` | 150 MB |
| MediaPipe + `hand_landmarker.task` | `web/vendor/mediapipe/` | 26 MB (incluido) |

Los gestos con la cámara usan los archivos locales de `web/vendor/mediapipe/`
(versión 0.10.14), así que no dependen de CDN ni de internet. Para ampliar
gestos o funciones se toca `web/gestos*.js` y `cerebro/web.py`; el bloque
`vendor/` se puede sustituir completo al actualizar MediaPipe.

## Arranque

```bash
cd ~/1_HAL_OPENCODE
./arrancar.sh
```

Abre la ventana en `http://127.0.0.1:8765`, arranca el servidor oculto de
OpenCode en `127.0.0.1:4096` con la configuración de `entorno/opencode/` y
lanza (o adopta) el daemon de voz. Deja la terminal abierta: al cerrarla se
para. Para no abrir Chrome: `./arrancar.sh --sin-ventana`. Prueba rápida de
extremo a extremo: `./arrancar.sh --test`.

Si tenías la instalación antigua en `~/.voz-opencode` en marcha, párala antes
de arrancar la nueva para que no compitan por el micrófono. Cuando compruebes
que todo va bien, puedes borrar `~/.voz-opencode` a mano.

## Voz e interfaz

Para enrolar o rehacer tu huella de voz (opcional, una vez por persona):

```bash
entorno/venv/bin/python voz/enrolar.py
```

Más detalles en `voz/VOZ_BIOMETRIA.md`. Los gestos con la cámara se activan y
configuran desde la propia interfaz.

## Música

```bash
hal_musica play "Queen Bohemian Rhapsody"
hal_musica pause
hal_musica resume
hal_musica stop
hal_musica status
hal_musica volume 60
```

`play` acepta una búsqueda, una URL o un archivo local. También puedes usar
`bin/hal_musica`. mpv queda en segundo plano y se controla por su socket IPC
en `datos/musica/`.

## Seguridad

- El servidor escucha solo en `127.0.0.1`.
- El agente `hal` trabaja con una lista blanca de permisos generada en
  `entorno/opencode/opencode.jsonc`: puede leer y escribir en las carpetas
  visibles del home, pero no borrar, no ejecutar comandos arbitrarios y no
  entrar en carpetas ocultas, `0_PASSWORDS`, `entorno/` ni ficheros de
  credenciales.
- No se versionan contraseñas, perfiles de navegador, capturas, historiales,
  datos biométricos ni `entorno/`.

## Copias de seguridad

- **Repositorio**: solo código y configuración. Los datos de ejecución y
  `entorno/` están en `.gitignore`.
- **Copia completa local**: un `.tar.zst` con el proyecto entero (incluidos
  `entorno/`, venv, modelos, huella de voz) y la configuración/credenciales de
  OpenCode, guardado fuera del repositorio:

  ```bash
  bin/copia_completa.sh
  bin/copia_completa.sh /media/disco_externo
  ```

  Contiene secretos: no se sube a ningún sitio.
