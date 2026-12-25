# eldelas overlay

<img src="programa/recursos/icono.png" alt="Icono de eldelas overlay" width="96">

[![Licencia: GPL-3.0](https://img.shields.io/badge/licencia-GPL--3.0-blue.svg)](LICENSE)
![Python 3](https://img.shields.io/badge/python-3-blue.svg)
![Windows](https://img.shields.io/badge/plataforma-Windows-blue.svg)

Convierte un replay de **osu!standard** (`.osr`) en un video con **intro** y **outro** animadas.

Abre `render.bat`, pon el client id y el client secret de tu aplicación de osu! en **Configuración** y renderiza desde **Render**. Los videos quedan en `videos/`.

**danser no viene incluido.** Cada persona lo descarga aparte.

## Ejemplo de la plantilla neon

Así se ven la intro y la outro de `neon` después del primer uso. GitHub muestra el GIF y el fotograma; el video completo está en el enlace.

### Intro

![Intro de la plantilla neon](programa/ejemplos/neon/intro.gif)

![Fotograma de la intro neon](programa/ejemplos/neon/intro.png)

[Ver el video de la intro](programa/ejemplos/neon/intro.mp4) (MP4, H.264 + AAC)

### Outro

![Outro de la plantilla neon](programa/ejemplos/neon/outro.gif)

![Fotograma de la outro neon](programa/ejemplos/neon/outro.png)

[Ver el video de la outro](programa/ejemplos/neon/outro.mp4) (MP4, H.264 + AAC)

## Qué necesitas

- Windows
- Python 3, desde [python.org](https://www.python.org/)
- osu!stable
- [danser](https://github.com/Wieku/danser-go/releases)
- Una aplicación OAuth de osu!

`instalar.bat` instala los paquetes de Python, CustomTkinter para la ventana y el Chromium de Playwright.

## Primer uso

1. Clona el repositorio y entra en la carpeta:

   ```text
   git clone https://github.com/Slariux/eldelas-overlay.git eldelas_overlay
   ```

2. Haz doble clic en `instalar.bat` y espera a que termine.
3. Descarga danser y copia su contenido dentro de `danser/`. Tiene que existir `danser/danser-cli.exe`.
4. En [osu.ppy.sh](https://osu.ppy.sh) entra en **Ajustes > OAuth > Nueva aplicación OAuth**. Crea la aplicación. La URL de callback puede quedar vacía.
5. Haz doble clic en `render.bat`. Se abre la ventana moderna, sin consola. Si falta CustomTkinter, vuelve a ejecutar `instalar.bat`.
6. Ve a **Configuración**, pega el **Client ID** y el **Client Secret**, y pulsa **Guardar**.
7. Vuelve a **Render**, elige o arrastra un `.osr` y pulsa **Renderizar**.

`config.json` se crea al guardar. No lo subas al repositorio y no lo compartas: ahí quedan tu client id y tu client secret.

## La ventana

`render.bat` abre la ventana. El icono se ve en la cabecera, en la barra de título y en la barra de tareas.

Hay dos pestañas: **Render** y **Configuración**.

### Render

Aquí se hace el video.

- Elige la plantilla. La de serie es `neon`.
- Marca **Exportar intro y outro sueltas** si también quieres `intro.mp4` y `outro.mp4`.
- Arrastra uno o varios `.osr` a la ventana, o pulsa **Elegir .osr**.
- **Quitar** saca de la lista el replay seleccionado.
- **Vista previa** genera solo la intro y la outro, sin renderizar la partida con danser.
- **Renderizar** hace el video completo. Si la cola termina con algún video bien, se abre la carpeta de salida.
- La barra y el texto de estado dicen en qué paso va.
- **Cancelar** detiene el trabajo en curso y la cola. Después puedes volver a usar la ventana.
- **Cola** muestra cada replay: pendiente, en curso, terminó, falló o cancelado.

Si falta el client id o el client secret, la ventana te lleva a **Configuración**. Si algo falla, el error aparece en la ventana.

Al lanzar un render o una vista previa se guardan la plantilla y la casilla de exportar intro y outro. El resto se cambia en **Configuración**.

### Configuración

Aquí ves y guardas todas las opciones. No hace falta editar `config.json` a mano.

- Arriba están **Client ID** y **Client Secret**, listos para pegar.
- El secret se ve oculto. **Mostrar el secret** sirve para revisarlo.
- Debajo están las carpetas, el perfil de danser, la plantilla, el codificador y las casillas de outro, congelar inicio y exportar intro/outro.
- **Guardar** escribe `config.json`. Si falta el client id o el client secret, avisa y no guarda.

Las rutas vacías usan las carpetas del proyecto: `danser/` y `videos/`.

Si cambias algo en esta pestaña, pulsa **Guardar** antes de renderizar.

## Si prefieres la consola

Arrastra uno o varios `.osr` sobre `render.bat`. El render sigue por consola, sin abrir la ventana. Esa consola se queda visible para ver el progreso.

Antes hace falta haber guardado el client id y el client secret.

## Dónde quedan los videos

Los resultados van a `videos/`. En esa carpeta hay un `LEEME.txt` que lo recuerda.

Para cada replay se crea una carpeta con el nombre del `.osr`, sin la extensión. Dentro queda:

- el video de la replay, por ejemplo `Artista - Título [Dificultad].mp4`
- un `.txt` con el jugador, el mapa y el resultado, listo para copiar al publicar
- si pediste exportarlas, también `intro.mp4` y `outro.mp4`

La vista previa guarda `intro.mp4`, `outro.mp4` y un solo `.txt`.

Si esa carpeta ya tiene un video, no se pisa: se crea otra con `(2)`, `(3)`, etc. Una carpeta vacía o sin videos sí se reutiliza. Si el nombre es demasiado largo para Windows, se acorta.

Si en **Configuración** pones otra carpeta de salida, esa ruta es la carpeta padre. Dentro se crea igual la carpeta del `.osr`.

Si en la cola hay varios `.osr`, cada uno se procesa aunque otro falle.

## Problemas comunes

**La ventana no abre.** Comprueba que Python 3 está instalado y que `instalar.bat` terminó bien, incluido CustomTkinter. Luego vuelve a abrir `render.bat`.

**Pide client id o client secret.** Entra en **Configuración**, pégalos y pulsa **Guardar**. Sin esos dos datos no se puede consultar la API de osu!.

**No encuentra danser.** Tiene que existir `danser/danser-cli.exe`. Si danser está en otra carpeta, indícala en **Configuración > Carpeta de danser**.

**Falta Chromium.** Vuelve a ejecutar `instalar.bat`. Playwright lo usa para dibujar la intro y la outro.

**El mapa no está o el MD5 no coincide.** El programa intenta descargar la versión exacta del replay. Hace falta conexión a internet y que la API de osu! responda.

**El jugador no tiene perfil público.** El render sigue con los datos del replay.

**El video no usa la GPU.** En **Configuración**, deja el codificador en `auto`. Si no hay GPU compatible, usa CPU. `cpu` fuerza el codificador por CPU.

**Quieres otro video del mismo replay.** No se sobrescribe el anterior. El nuevo queda en una carpeta con `(2)`, `(3)`, etc.

**Un render se queda a medias.** Pulsa **Cancelar**. El video temporal de danser se borra al terminar o al cortar.

## Qué hace el programa

- Lee el `.osr`, identifica el mapa por MD5 y pide datos del jugador y del beatmap a la API v2 de osu!.
- Si no tienes la versión exacta del mapa, la descarga y comprueba que el MD5 coincida.
- Renderiza la partida con **danser-cli**.
- Captura la gráfica de dificultad de danser para la intro. Si esa captura falla, usa **rosu-pp**.
- Añade una intro de 4.3 s a 60 fps y, si está activada, una outro de 5.0 s.
- Puede congelar el primer fotograma del gameplay mientras dura la intro.
- Codifica con GPU NVIDIA, AMD o Intel cuando puede, y usa CPU si no.
- El video sale en MP4 con H.264, yuv420p, audio AAC e índice al inicio (`faststart`).
- No sobrescribe videos existentes.

## Opciones

Estas opciones se editan en **Configuración**. También viven en `config.json`. `config.example.json` trae las mismas claves, con marcadores en el client id y el client secret.

| Clave | Por defecto | Para qué sirve |
| :--- | :--- | :--- |
| `client_id` | vacío | ID de tu aplicación OAuth de osu! |
| `client_secret` | vacío | Secreto de tu aplicación OAuth de osu! |
| `danser_dir` | vacío | Carpeta de danser. Vacío = `danser/` del proyecto |
| `perfil_danser` | vacío | Perfil en `danser/settings`. Vacío = `default` |
| `carpeta_videos` | vacío | Solo si cambiaste la carpeta de salida en danser |
| `carpeta_salida` | vacío | Carpeta padre de los resultados. Vacío = `videos/` |
| `congelar_inicio` | `false` | Congela el primer fotograma durante la intro |
| `outro` | `true` | Añade la pantalla de resultados animada al final |
| `exportar_intro_outro` | `false` | Además del video completo, genera `intro.mp4` y `outro.mp4` |
| `plantilla` | `"neon"` | Nombre de la carpeta en `programa/templates/` |
| `codificador` | `"auto"` | `"auto"` usa GPU si hay, si no CPU. `"cpu"` fuerza CPU |

Para añadir otra plantilla, crea una carpeta dentro de `programa/templates/` con su propio `intro.html` y `outro.html`. Cada archivo tiene que definir `init` y `render`, igual que `neon`.

## Archivos del proyecto

Esto es lo que viene en el repositorio:

```text
eldelas_overlay/
├── .gitignore
├── LICENSE
├── README.md
├── config.example.json
├── instalar.bat
├── render.bat
├── programa/
│   ├── requirements.txt
│   ├── src/
│   │   ├── __init__.py
│   │   ├── abrir_sin_consola.py
│   │   ├── cli.py
│   │   ├── control.py
│   │   ├── replay.py
│   │   ├── osu_api.py
│   │   ├── danser.py
│   │   ├── overlay.py
│   │   ├── ventana.py
│   │   └── video.py
│   ├── templates/
│   │   └── neon/
│   │       ├── intro.html
│   │       └── outro.html
│   ├── recursos/
│   │   ├── icono.png
│   │   └── icono.ico
│   └── ejemplos/
│       └── neon/
│           ├── intro.mp4
│           ├── outro.mp4
│           ├── intro.gif
│           ├── outro.gif
│           ├── intro.png
│           └── outro.png
└── videos/
    └── LEEME.txt
```

Esto se queda solo en tu PC y no se sube al repositorio:

- `config.json`: tu configuración, con client id y client secret
- `danser/`: la instalación de danser
- `videos/`: los videos finales, salvo `videos/LEEME.txt`
- `cache/`: la calculadora rosu-pp; se descarga sola la primera vez que hace falta
- `*.osr`: los replays que uses; no forman parte del repositorio

## Licencia

Este proyecto se publica bajo la [GNU General Public License v3.0](LICENSE).

danser, ffmpeg, Playwright y la API de osu! tienen sus propias licencias y condiciones. Este repositorio no incluye los binarios de danser.
