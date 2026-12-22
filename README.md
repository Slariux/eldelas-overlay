# eldelas_overlay

Renderiza replays de **osu!standard** (`.osr`) con **danser** y les añade automáticamente una **intro** (4.3 s) y una **outro** (5.0 s) animadas al estilo de los videos de cPol.

## Estructura del proyecto

```text
eldelas_overlay/
├── render.bat            # Arrastra uno o varios .osr aquí para renderizar
├── instalar.bat          # Instala dependencias de Python y Chromium
├── config.json           # Tu configuración local (no compartir)
├── config.example.json   # Plantilla de configuración
├── requirements.txt      # Dependencias Python
├── src/
│   ├── cli.py            # Orquestador principal
│   ├── replay.py         # Lectura binaria de .osr y stats con mods
│   ├── osu_api.py        # API v2 de osu!, manejo de perfiles 404 y descarga de mapas
│   ├── danser.py         # Ejecución de danser, estrellas/PP, top plays y curva de dificultad
│   ├── overlay.py        # Renderizado HTML paralelo (Playwright) y respaldo rosu-pp
│   └── video.py          # Detección GPU/CPU y unión rápida por segmentos (-c copy)
├── templates/
│   ├── intro.html        # Diseño y animación de la intro
│   └── outro.html        # Diseño y animación de la outro
├── cache/
│   └── rosu/             # Calculadora rosu-pp descargada automáticamente
├── danser/               # Carpeta de danser (danser-cli.exe)
└── videos/               # Videos finales exportados
```

## Instalación (una sola vez)

1. Instala Python desde [python.org](https://www.python.org/).
2. Haz doble clic en `instalar.bat`.
3. Coloca la carpeta de `danser` dentro de `eldelas_overlay\danser`.
4. En **osu.ppy.sh > Ajustes > OAuth > Nueva aplicación OAuth**, crea una aplicación (la URL de callback puede quedar vacía).
5. Copia `config.example.json` como `config.json` y rellena `client_id` y `client_secret`. **No compartas `config.json`.**

## Uso

Arrastra uno o varios archivos `.osr` sobre `render.bat`.  
El video final se guarda en `videos/Artista - Título [Dificultad].mp4` (si ya existe, añade `(2)`, `(3)`, etc.) y la copia temporal de `danser/videos` se elimina automáticamente al terminar.

## Opciones en `config.json`

| Clave | Por defecto | Descripción |
| :--- | :--- | :--- |
| `danser_dir` | `""` | Ruta de `danser` (vacío = autodetectar dentro del proyecto) |
| `perfil_danser` | `""` | Nombre del perfil en `danser/settings` (vacío = `default`) |
| `carpeta_videos` | `""` | Solo si cambiaste la carpeta de salida en danser |
| `congelar_inicio` | `false` | Congela el primer fotograma durante la intro |
| `outro` | `true` | Añade la pantalla de resultados animada al final |
| `codificador` | `"auto"` | `"auto"` (prioriza GPU NVIDIA/AMD/Intel con respaldo CPU) o `"cpu"` |

Para ajustar colores, tipografía o tiempos de las animaciones, edita `templates/intro.html` y `templates/outro.html`.
