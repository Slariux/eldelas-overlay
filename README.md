# eldelas_overlay

[![Licencia: GPL-3.0](https://img.shields.io/badge/licencia-GPL--3.0-blue.svg)](LICENSE)
![Python 3](https://img.shields.io/badge/python-3-blue.svg)
![Windows](https://img.shields.io/badge/plataforma-Windows-blue.svg)

Renderiza replays de **osu!standard** (`.osr`) con **danser** y les añade automáticamente una **intro** (4.3 s) y una **outro** (5.0 s) animadas al estilo de los videos de cPol.

Este repositorio contiene el código, las plantillas y un ejemplo de configuración. **danser no se redistribuye aquí**: cada persona lo descarga desde su distribución oficial.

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
│   ├── cli.py
│   ├── replay.py
│   ├── osu_api.py
│   ├── danser.py
│   ├── overlay.py
│   └── video.py
└── templates/
    ├── intro.html
    └── outro.html
```

Carpetas y archivos solo locales (no se suben al repositorio):

- `config.json` — tu configuración, con `client_id` y `client_secret`
- `danser/` — instalación de danser (`danser-cli.exe`, ajustes y credenciales propias)
- `videos/` — videos finales exportados (u otra carpeta si configuras `carpeta_salida`)
- `cache/` — calculadora rosu-pp; el programa la descarga sola la primera vez que hace falta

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

Arrastra uno o varios archivos `.osr` sobre `render.bat`.  
El video final se guarda en `videos/Artista - Título [Dificultad].mp4` (o en `carpeta_salida` si la indicas; si ya existe, añade `(2)`, `(3)`, etc.) y la copia temporal de `danser/videos` se elimina automáticamente al terminar.

## Opciones en `config.json`

| Clave | Por defecto | Descripción |
| :--- | :--- | :--- |
| `danser_dir` | `""` | Ruta de `danser` (vacío = carpeta `danser/` del proyecto) |
| `perfil_danser` | `""` | Nombre del perfil en `danser/settings` (vacío = `default`) |
| `carpeta_videos` | `""` | Solo si cambiaste la carpeta de salida en danser |
| `carpeta_salida` | `""` | Carpeta de los videos finales (vacío = `videos/`) |
| `congelar_inicio` | `false` | Congela el primer fotograma durante la intro |
| `outro` | `true` | Añade la pantalla de resultados animada al final |
| `codificador` | `"auto"` | `"auto"` (prioriza GPU NVIDIA/AMD/Intel con respaldo CPU) o `"cpu"` |

Para ajustar colores, tipografía o tiempos de las animaciones, edita `templates/intro.html` y `templates/outro.html`.

## Licencia

Este proyecto se publica bajo la [GNU General Public License v3.0](LICENSE).

danser, ffmpeg, Playwright y la API de osu! tienen sus propias licencias y condiciones. Este repositorio no incluye los binarios de danser.
