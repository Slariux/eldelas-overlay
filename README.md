# eldelas_overlay

<img src="icono.png" alt="Icono de eldelas overlay" width="96">

[![Licencia: GPL-3.0](https://img.shields.io/badge/licencia-GPL--3.0-blue.svg)](LICENSE)
![Python 3](https://img.shields.io/badge/python-3-blue.svg)
![Windows](https://img.shields.io/badge/plataforma-Windows-blue.svg)

Renderiza replays de **osu!standard** (`.osr`) con **danser** y les añade una **intro** (4.3 s) y una **outro** (5.0 s) animadas.

Este repositorio trae el código, las plantillas y un ejemplo de configuración. **danser no se incluye**: cada persona lo descarga desde su distribución oficial.

## Primer uso

1. Instala Python 3 desde [python.org](https://www.python.org/).
2. Clona este repositorio:

   ```text
   git clone https://github.com/Slariux/eldelas-overlay.git eldelas_overlay
   ```

3. Entra en la carpeta y haz doble clic en `instalar.bat`.
4. Descarga [danser](https://github.com/Wieku/danser-go/releases) y coloca su contenido en `danser/`. Tiene que quedar `danser/danser-cli.exe`.
5. En **osu.ppy.sh > Ajustes > OAuth > Nueva aplicación OAuth**, crea una aplicación. La URL de callback puede quedar vacía.
6. Haz doble clic en `render.bat`. Se abre la ventana, sin consola.
7. Entra en la pestaña **Configuración**, pega el **Client ID** y el **Client Secret**, y pulsa **Guardar**. El secret se ve oculto; **Mostrar el secret** sirve para revisarlo. `config.json` no se sube al repositorio y no debes compartirlo.
8. Vuelve a **Render**, elige o arrastra un `.osr` y pulsa **Renderizar**.

Los videos quedan en `videos/`. Cada replay tiene su propia carpeta. Si esa carpeta ya tiene un video, el siguiente render usa `(2)`, `(3)`, etc.

## La ventana

Haz doble clic en `render.bat` para abrirla. Tiene dos pestañas. El icono aparece en la ventana, en la barra de título y en la barra de tareas.

### Render

Aquí se hace el trabajo de siempre:

- Eliges la plantilla y, si quieres, marcas **Exportar intro y outro sueltas**.
- Arrastras o eliges uno o varios `.osr`.
- **Renderizar** hace el video completo.
- **Vista previa** genera solo la intro y la outro, sin renderizar la partida con danser.
- La barra y el texto de estado dicen qué está haciendo el programa.
- **Cancelar** detiene el render en curso y la cola. Después puedes volver a usar la ventana.
- Si algo falla, el error aparece en la ventana.

Durante el render no se abren consolas vacías de los procesos internos. Al lanzar un render se guardan la plantilla y la exportación de intro y outro. El resto de la configuración se cambia en la otra pestaña.

### Configuración

Aquí ves y guardas todas las opciones, sin editar `config.json` a mano.

- Arriba están **Client ID** y **Client Secret**, listos para pegar.
- El secret va oculto, con la opción de mostrarlo.
- Debajo están las carpetas, el perfil de danser, la plantilla, el codificador y las casillas de outro, congelar inicio y exportar intro/outro.
- **Guardar** escribe `config.json`. Si falta el client id o el client secret, avisa y no guarda.

Las rutas vacías usan las carpetas del proyecto: `danser/` y `videos/`.

## Si prefieres la consola

Si arrastras uno o varios `.osr` sobre `render.bat`, el render sigue por consola, sin abrir la ventana. Esa consola se queda visible para ver el progreso. Los procesos internos tampoco abren consolas vacías extra. Antes hace falta haber guardado client id y client secret.

## Dónde queda cada cosa

Para cada replay, el programa crea una carpeta con el nombre del `.osr` (sin la extensión) y guarda ahí el resultado. Si esa carpeta ya existe y contiene al menos un video, no se reutiliza: se crea otra con el mismo nombre y el sufijo `(2)`, `(3)`, etc. Una carpeta vacía o sin videos sí se puede reutilizar. Si el nombre es demasiado largo para Windows, se acorta.

- Sin exportar intro y outro sueltas: solo el video de la replay, por ejemplo  
  `videos/NombreDelReplay/Artista - Título [Dificultad].mp4`
- Con esa opción activada: el mismo video completo, más `intro.mp4` y `outro.mp4` en esa carpeta.

Si configuras otra carpeta de salida, esa ruta es la carpeta padre y dentro se crea la carpeta del `.osr`. Junto al video de la replay queda un `.txt` con el jugador, el mapa y el resultado. `intro.mp4` y `outro.mp4` sueltos no llevan ese texto. La vista previa guarda `intro.mp4`, `outro.mp4` y un solo `.txt`.

Si en la cola hay varios `.osr`, cada uno se procesa aunque otro falle.

## Funciones

- Lee el `.osr`, identifica el mapa por MD5 y obtiene datos del jugador y del beatmap con la API v2 de osu!.
- Si no tienes la versión exacta del mapa, la descarga sola y comprueba que el MD5 coincida con el del replay.
- Si el jugador no tiene perfil público, sigue el render con los datos del replay.
- Renderiza el replay con **danser-cli**.
- Captura la gráfica de dificultad de danser para la intro. Si esa captura falla, usa **rosu-pp** como respaldo.
- Añade una intro animada (4.3 s, 60 fps) y, si está activada, una outro animada (5.0 s).
- Usa la plantilla `neon` por defecto. Se puede elegir otra.
- Puede congelar el primer fotograma del gameplay mientras dura la intro.
- Codifica con GPU NVIDIA, AMD o Intel cuando está disponible, y usa CPU si no.
- El video sale en MP4 con H.264, yuv420p, audio AAC e índice al inicio (`faststart`).
- No sobrescribe videos existentes.
- Borra el video temporal que danser deja en su carpeta de salida al terminar.

## Ejemplo de la plantilla neon

Así se ven la intro y la outro de `neon`. GitHub muestra el GIF y el fotograma; el video completo está en el enlace.

### Intro

![Intro de la plantilla neon](ejemplos/neon/intro.gif)

![Fotograma de la intro neon](ejemplos/neon/intro.png)

[Ver el video de la intro](ejemplos/neon/intro.mp4) (MP4, H.264 + AAC)

### Outro

![Outro de la plantilla neon](ejemplos/neon/outro.gif)

![Fotograma de la outro neon](ejemplos/neon/outro.png)

[Ver el video de la outro](ejemplos/neon/outro.mp4) (MP4, H.264 + AAC)

## Requisitos

- Windows
- Python 3
- osu!stable
- [danser](https://github.com/Wieku/danser-go/releases)
- Chromium de Playwright (lo instala `instalar.bat`)

## Estructura

Archivos versionados:

```text
eldelas_overlay/
├── .gitignore
├── LICENSE
├── README.md
├── config.example.json
├── requirements.txt
├── instalar.bat
├── render.bat
├── icono.png
├── icono.ico
├── src/
│   ├── __init__.py
│   ├── abrir_sin_consola.py
│   ├── cli.py
│   ├── control.py
│   ├── replay.py
│   ├── osu_api.py
│   ├── danser.py
│   ├── overlay.py
│   ├── ventana.py
│   └── video.py
├── templates/
│   └── neon/
│       ├── intro.html
│       └── outro.html
├── videos/
│   └── LEEME.txt
└── ejemplos/
    └── neon/
        ├── intro.mp4
        ├── outro.mp4
        ├── intro.gif
        ├── outro.gif
        ├── intro.png
        └── outro.png
```

Carpetas y archivos solo locales (no se suben al repositorio):

- `config.json` — tu configuración, con client id y client secret
- `danser/` — instalación de danser (`danser-cli.exe`, ajustes y credenciales propias)
- `videos/` — videos finales, salvo `videos/LEEME.txt`
- `cache/` — calculadora rosu-pp; el programa la descarga sola la primera vez que hace falta
- `*.osr` — los replays que arrastras; no forman parte del repositorio

## Opciones

Estas opciones se editan en la pestaña **Configuración**. También viven en `config.json`.

| Clave | Por defecto | Descripción |
| :--- | :--- | :--- |
| `client_id` | vacío | ID de tu aplicación OAuth de osu! |
| `client_secret` | vacío | Secreto de tu aplicación OAuth de osu! |
| `danser_dir` | vacío | Ruta de `danser` (vacío = carpeta `danser/` del proyecto) |
| `perfil_danser` | vacío | Nombre del perfil en `danser/settings` (vacío = `default`) |
| `carpeta_videos` | vacío | Solo si cambiaste la carpeta de salida en danser |
| `carpeta_salida` | vacío | Carpeta padre de los resultados (vacío = `videos/`) |
| `congelar_inicio` | `false` | Congela el primer fotograma durante la intro |
| `outro` | `true` | Añade la pantalla de resultados animada al final |
| `exportar_intro_outro` | `false` | Además del video completo, genera `intro.mp4` y `outro.mp4` sueltos |
| `plantilla` | `"neon"` | Nombre de la carpeta en `templates/` |
| `codificador` | `"auto"` | `"auto"` (GPU si hay, si no CPU) o `"cpu"` |

La plantilla actual es `neon`: sus archivos están en `templates/neon/intro.html` y `templates/neon/outro.html`. Para añadir otra plantilla, crea una carpeta nueva dentro de `templates/` con su propio `intro.html` y `outro.html`. Cada archivo tiene que definir `init` y `render`, igual que `neon`.

## Licencia

Este proyecto se publica bajo la [GNU General Public License v3.0](LICENSE).

danser, ffmpeg, Playwright y la API de osu! tienen sus propias licencias y condiciones. Este repositorio no incluye los binarios de danser.
