# eldelas_overlay

[![Licencia: GPL-3.0](https://img.shields.io/badge/licencia-GPL--3.0-blue.svg)](LICENSE)
![Python 3](https://img.shields.io/badge/python-3-blue.svg)
![Windows](https://img.shields.io/badge/plataforma-Windows-blue.svg)

Renderiza replays de **osu!standard** (`.osr`) con **danser** y les añade automáticamente una **intro** (4.3 s) y una **outro** (5.0 s) animadas.

Este repositorio contiene el código, las plantillas y un ejemplo de configuración. **danser no se redistribuye aquí**: cada persona lo descarga desde su distribución oficial.

## Funciones

- Lee el `.osr`, identifica el mapa por MD5 y obtiene datos del jugador y del beatmap con la API v2 de osu!.
- Si no tienes la versión exacta del mapa, la descarga sola: primero desde osu.ppy.sh y, si hace falta, desde espejos públicos. Comprueba que el MD5 coincida con el del replay.
- Si el jugador no tiene perfil público (restringido o con nombre cambiado), sigue el render con los datos del replay.
- Renderiza el replay con **danser-cli**.
- Captura la gráfica de dificultad de danser para la intro. Si esa captura falla, usa **rosu-pp** como respaldo (se descarga una vez en `cache/rosu`).
- Añade una **intro** animada (4.3 s, 60 fps) con datos del jugador, del mapa, mods, estrellas y la curva de dificultad.
- Añade una **outro** animada (5.0 s) con el resultado de la partida: grado, PP, combo, precisión, mods y top plays. Se puede desactivar.
- Usa la plantilla de diseño `neon` por defecto. Se puede elegir otra con `plantilla`.
- Puede congelar el primer fotograma del gameplay mientras dura la intro (`congelar_inicio`).
- Codifica con GPU NVIDIA, AMD o Intel cuando está disponible, y usa CPU si no (`codificador`).
- El video final, y la intro y la outro sueltas, salen en MP4 con H.264, yuv420p, audio AAC e índice al inicio (`faststart`), para poder reproducirlos en Twitter y en Discord móvil.
- Une intro, gameplay y outro recodificando solo los extremos cuando danser ya entregó H.264. Si el video de danser viene en HEVC u otro formato, recodifica el resultado completo a H.264.
- Guarda cada render en una carpeta con el nombre del `.osr`, dentro de `videos/` o de `carpeta_salida`. Si esa carpeta ya tiene un video, el siguiente render va a una carpeta nueva con sufijo `(2)`, `(3)`, etc.
- Con `exportar_intro_outro` activado, además del video completo genera `intro.mp4` y `outro.mp4` sueltos, listos para usar al editar.
- Acepta uno o varios `.osr` en la misma ejecución. Si uno falla, la cola sigue con el resto y al final indica cuáles terminaron y cuáles fallaron.
- Al abrir `render.bat` sin archivos se muestra una ventana para elegir la plantilla y si se exportan la intro y la outro sueltas, sin editar `config.json` a mano. La ventana muestra el avance, el estado y los errores, y permite cancelar el render en curso. Durante el render no se abren consolas vacías de los procesos internos.
- La vista previa genera solo la intro y la outro de ese replay, sin renderizar la partida con danser.
- Junto al video de la replay deja un `.txt` con el jugador, el mapa y el resultado, listo para copiar al publicar. La intro y la outro sueltas no llevan ese archivo.
- No sobrescribe videos existentes: si la carpeta del `.osr` ya tiene un video, crea otra carpeta; si un archivo ya está, añade `(2)`, `(3)`, etc.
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

- `config.json` — tu configuración, con `client_id` y `client_secret`
- `danser/` — instalación de danser (`danser-cli.exe`, ajustes y credenciales propias)
- `videos/` — videos finales; cada replay queda en `videos/<nombre del .osr>/` (u otra carpeta padre si configuras `carpeta_salida`). Si esa carpeta ya tiene un video, el siguiente render usa `videos/<nombre del .osr> (2)/`, `(3)`, etc. Si el nombre es demasiado largo para Windows, se acorta
- `cache/` — calculadora rosu-pp; el programa la descarga sola la primera vez que hace falta
- `*.osr` — los replays que arrastras; no forman parte del repositorio

## Instalación (una sola vez)

1. Clona este repositorio:

   ```text
   git clone https://github.com/Slariux/eldelas-overlay.git eldelas_overlay
   ```

2. Instala Python 3 desde [python.org](https://www.python.org/).
3. Entra en la carpeta y haz doble clic en `instalar.bat`.
4. Descarga danser desde su [distribución oficial](https://github.com/Wieku/danser-go/releases) y coloca su contenido en `danser/` (debe quedar `danser/danser-cli.exe`).
5. En **osu.ppy.sh > Ajustes > OAuth > Nueva aplicación OAuth**, crea una aplicación (la URL de callback puede quedar vacía).
6. Copia `config.example.json` como `config.json` y rellena `client_id` y `client_secret`. **`config.json` no se sube al repositorio y no debes compartirlo.**

## Uso

Haz doble clic en `render.bat` para abrir la ventana. La consola no se queda abierta. Ahí eliges la plantilla, marcas si quieres exportar la intro y la outro sueltas, y arrastras o eliges uno o varios `.osr`. Esos dos datos se guardan en `config.json` y el resto de la configuración no se toca. **Renderizar** hace el video completo. **Vista previa** genera solo la intro y la outro, sin renderizar la partida con danser. La barra y el texto de estado muestran qué está haciendo el programa. **Cancelar** detiene el render en curso y la cola, y la ventana se puede volver a usar. Si algo falla, el error aparece en la ventana. Durante el render no se abren consolas vacías de los procesos internos.

Si arrastras uno o varios `.osr` sobre `render.bat`, el render sigue por consola, sin abrir la ventana. Esa consola sí se queda visible para ver el progreso. Los procesos internos tampoco abren consolas vacías extra.

Para cada replay, el programa crea una carpeta con el nombre del `.osr` (sin la extensión) y guarda ahí el resultado. Si esa carpeta ya existe y contiene al menos un video, no se reutiliza: se crea otra con el mismo nombre y el sufijo `(2)`, `(3)`, etc., y ahí van el video completo y, si aplica, `intro.mp4` y `outro.mp4`. Una carpeta vacía o sin videos sí se puede reutilizar. Si esa carpeta o el archivo harían que la ruta pase el límite clásico de Windows, se acorta el nombre y se conserva un texto reconocible, también al añadir el sufijo. Si dos replays distintos quedarían con el mismo nombre recortado, se añade un sufijo corto para que no se pisen.

- Con `exportar_intro_outro` en `false` (valor por defecto): solo el video de la replay con intro y outro, por ejemplo  
  `videos/NombreDelReplay/Artista - Título [Dificultad].mp4`
- Con `exportar_intro_outro` en `true`: el mismo video completo, más `intro.mp4` y `outro.mp4` sueltos en esa carpeta, para añadirlos al editar.

Si configuras `carpeta_salida`, esa ruta es la carpeta padre y dentro se crea la carpeta del `.osr`, o la siguiente con sufijo `(2)`, `(3)` si esa carpeta ya tiene un video. Si un archivo ya existe, se añade `(2)`, `(3)`, etc. La copia temporal de danser se elimina al terminar.

Junto al video de la replay queda un archivo `.txt` con el mismo nombre. Trae el jugador, el mapa y el resultado para copiarlo al publicar. `intro.mp4` y `outro.mp4` sueltos no llevan ese texto. La vista previa guarda `intro.mp4`, `outro.mp4` y un solo `.txt` en la carpeta del replay, con la misma regla de carpeta nueva si ya hay un video.

Si en la cola hay varios `.osr`, cada uno se procesa aunque otro falle. Al terminar se ve cuáles terminaron y cuál falló.

## Opciones en `config.json`

| Clave | Por defecto | Descripción |
| :--- | :--- | :--- |
| `danser_dir` | `""` | Ruta de `danser` (vacío = carpeta `danser/` del proyecto) |
| `client_id` | `""` | ID de tu aplicación OAuth de osu! |
| `client_secret` | `""` | Secreto de tu aplicación OAuth de osu! |
| `perfil_danser` | `""` | Nombre del perfil en `danser/settings` (vacío = `default`) |
| `carpeta_videos` | `""` | Solo si cambiaste la carpeta de salida en danser |
| `carpeta_salida` | `""` | Carpeta padre de los resultados (vacío = `videos/`). Dentro se crea una carpeta por cada `.osr`; si ya tiene un video, el siguiente render usa `(2)`, `(3)`, etc. Los nombres largos se acortan para caber en Windows |
| `congelar_inicio` | `false` | Congela el primer fotograma durante la intro |
| `outro` | `true` | Añade la pantalla de resultados animada al final |
| `exportar_intro_outro` | `false` | Además del video completo, genera `intro.mp4` y `outro.mp4` sueltos en la misma carpeta de ese render |
| `plantilla` | `"neon"` | Nombre de la carpeta en `templates/` con el diseño de la intro y la outro. Si falta la clave, se usa `neon` |
| `codificador` | `"auto"` | `"auto"` (prioriza GPU NVIDIA/AMD/Intel con respaldo CPU) o `"cpu"`. La salida es siempre H.264 |

La plantilla actual es `neon`: sus archivos están en `templates/neon/intro.html` y `templates/neon/outro.html`. Para ajustar colores, tipografía o tiempos de ese diseño, edita esos dos archivos.

Para añadir otra plantilla, crea una carpeta nueva dentro de `templates/` con su propio `intro.html` y `outro.html`, y pon el nombre de esa carpeta en `plantilla`. Por ejemplo, `templates/otra/intro.html` y `templates/otra/outro.html` se usan con `"plantilla": "otra"`. Cada archivo tiene que definir `init` y `render`, igual que `neon`. Si el nombre no existe o le falta alguno de los dos archivos, el programa se detiene y lo indica.

## Licencia

Este proyecto se publica bajo la [GNU General Public License v3.0](LICENSE).

danser, ffmpeg, Playwright y la API de osu! tienen sus propias licencias y condiciones. Este repositorio no incluye los binarios de danser.
