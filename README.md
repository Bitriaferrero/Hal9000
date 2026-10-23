# HAL9000 — asistente de voz local

Asistente de voz que corre en este equipo, escucha por micrófono, responde con
voz y texto, y usa un agente local de OpenCode para leer y escribir archivos,
buscar contenido, abrir aplicaciones, consultar internet y poner música.

Todo escucha solo en `127.0.0.1`. No hay servicios expuestos a la red.

## Estructura

```
1_HAL_OPENCODE/
├── CEREBRO.py              punto de entrada: arranca servidor, daemon, web y ventana
├── config.json             puertos, modelo, audio y tiempos
├── cerebro/                supervisor, puente de voz, cliente de OpenCode, web y ondas
├── web/                    interfaz HAL9000 (ojo y ondas)
├── bin/hal_musica          reproductor mpv + yt-dlp con pausa y parada
├── opencode_config/        configuración aislada del agente `hal` y sus permisos
├── voz/                    copia del daemon de voz y sus módulos (se instala en ~/.voz-opencode)
├── datos/                  estado en ejecución (no se versiona)
├── requirements.txt        dependencias de HAL
├── requirements-voz.txt    dependencias del daemon de voz
├── instalar.sh             instalación reproducible en un equipo nuevo
├── COMANDOS.TXT            ejemplos de órdenes por voz y por texto
├── LEEME.TXT               cómo publicar el repositorio en GitHub
└── PLAN.md                 historial de fases y decisiones
```

## Requisitos

- Linux con PipeWire o PulseAudio.
- Python 3.10 o superior (probado con 3.14).
- `mpv`, `ffmpeg` y `pw-play` (paquete `pipewire-audio`).
- OpenCode en `~/.opencode/bin/opencode`.
- Micrófono y altavoces.

## Instalación

```bash
cd ~/1_HAL_OPENCODE
./instalar.sh
```

El instalador crea `~/.voz-opencode/venv`, instala las dependencias, copia los
módulos de `voz/` a `~/.voz-opencode`, crea los enlaces de `~/.local/bin` y
genera `datos/servidor_password.txt` si no existe. No sobrescribe el daemon si
está en marcha.

Los modelos de voz no caben en el repositorio. El instalador avisa de los que
faltan y de dónde descargarlos:

| Modelo | Destino | Tamaño |
|---|---|---|
| `vosk-model-small-es-0.42` | `~/.voz-opencode/vosk-model/` | 96 MB |
| `es_ES-sharvard-medium.onnx` y `.json` | `~/.voz-opencode/voices/` | 74 MB |
| `rnnoise_model.rnn` | `~/.voz-opencode/voices/` | 296 KB |
| `campplus.onnx` | `~/.voz-opencode/modelos_voz/` | 27 MB |

Sin los modelos, HAL arranca pero no reconoce ni sintetiza voz.

## Arranque

```bash
cd ~/1_HAL_OPENCODE
~/.voz-opencode/venv/bin/python CEREBRO.py
```

Abre la ventana en `http://127.0.0.1:8765`, arranca el servidor oculto de
OpenCode en `127.0.0.1:4096` y adopta el daemon de voz si ya estaba en marcha.
Deja la terminal abierta: al cerrarla se para.

## Música

```bash
hal_musica play "Queen Bohemian Rhapsody"
hal_musica pause
hal_musica resume
hal_musica stop
hal_musica status
hal_musica volume 60
```

`play` acepta una búsqueda, una URL o un archivo local. mpv queda en segundo
plano y se controla por su socket IPC en `datos/musica/`.

## Seguridad

- El servidor escucha solo en `127.0.0.1`.
- El agente `hal` trabaja con una lista blanca de permisos
  (`opencode_config/opencode.jsonc`): puede leer y escribir en las carpetas
  visibles del home, pero no borrar, no ejecutar comandos arbitrarios y no
  entrar en carpetas ocultas, `0_PASSWORDS` ni ficheros de credenciales.
- No se versionan contraseñas, perfiles de navegador, capturas, historiales ni
  datos biométricos.

## Copias de seguridad

- **Repositorio**: solo código y configuración. Los datos de ejecución están en
  `.gitignore`.
- **Copia completa local**: un archivo `.tar.zst` con todo, incluidos venv,
  modelos y credenciales, guardado fuera del repositorio. Contiene secretos: no
  se sube a ningún sitio.
