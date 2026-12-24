"""Punto de entrada CLI: renderiza uno o varios replays (.osr) con intro y outro."""
import json
import re
import sys
import time
from pathlib import Path

from .danser import buscar_danser, buscar_programa, capturar_curva, construir_resumen_final, ejecutar, extraer_estrellas
from .osu_api import crear_sesion, obtener_datos
from .overlay import OUTRO
from .video import aplicar_overlays

RAIZ = Path(__file__).resolve().parent.parent


def carpeta_salida(cfg):
    """Carpeta padre de los videos: carpeta_salida, o videos/ si está vacía."""
    indicada = str(cfg.get("carpeta_salida") or "").strip()
    carpeta = Path(indicada) if indicada else RAIZ / "videos"
    if not carpeta.is_absolute():
        carpeta = RAIZ / carpeta
    return carpeta


def nombre_seguro(texto, reserva="replay"):
    """Quita caracteres inválidos en Windows y recorta el nombre."""
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(texto))[:150].rstrip(". ")
    return nombre or reserva


def carpeta_replay(replay, cfg):
    """Carpeta del replay: videos/<nombre del .osr>/, o carpeta_salida/<nombre>/."""
    carpeta = carpeta_salida(cfg) / nombre_seguro(Path(replay).stem)
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def ruta_libre(carpeta, nombre):
    """Ruta .mp4 dentro de la carpeta, sin sobrescribir: añade (2), (3), etc."""
    salida, n = carpeta / f"{nombre}.mp4", 2
    while salida.exists():
        salida, n = carpeta / f"{nombre} ({n}).mp4", n + 1
    return salida


def ruta_salida(mapa, carpeta):
    """Artista - Título [Dificultad].mp4 en la carpeta del replay, sin sobrescribir."""
    nombre = nombre_seguro(f"{mapa['artista']} - {mapa['titulo']} [{mapa['dificultad']}]")
    return ruta_libre(carpeta, nombre)


def cargar_config():
    ruta = RAIZ / "config.json"
    if not ruta.is_file():
        raise SystemExit("Falta config.json. Copia config.example.json y rellena client_id y client_secret.")
    try:
        cfg = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise SystemExit("config.json no es un JSON válido.")
    if not isinstance(cfg, dict):
        raise SystemExit("config.json debe ser un objeto JSON.")
    return cfg


def procesar_replay(replay, cfg, sesion=None):
    replay = Path(replay).resolve()
    if not replay.is_file():
        raise SystemExit(f"No encuentro el replay: {replay}")
    if replay.suffix.lower() != ".osr":
        raise SystemExit(f"Solo se aceptan archivos .osr: {replay.name}")
    print(f"\n== {replay.name}\nBuscando datos en osu!...")
    info = obtener_datos(replay, cfg, sesion)
    base = Path(cfg["danser_dir"])
    nombre = f"overlay_{int(time.time())}"
    orden = [buscar_programa(cfg, "danser-cli"), f"-replay={replay}", f"-out={nombre}"]
    perfil, con_outro = cfg.get("perfil_danser"), cfg.get("outro", True)
    temporal = base / "settings" / "overlay_render.json"
    if con_outro:
        perfil_base = base / "settings" / f"{perfil or 'default'}.json"
        if not perfil_base.is_file():
            raise SystemExit(f"No encuentro el perfil de danser: {perfil_base}")
        ajustes = json.loads(perfil_base.read_text(encoding="utf-8-sig"))
        ajustes["Gameplay"].update(ShowResultsScreen=True, ResultsScreenTime=OUTRO - 1)
        temporal.write_text(json.dumps(ajustes), encoding="utf-8")
        perfil = "overlay_render"
    if perfil:
        orden.append(f"-settings={perfil}")
    try:
        log = ejecutar(orden, base)
    finally:
        temporal.unlink(missing_ok=True)

    estrellas = extraer_estrellas(log)
    if estrellas:
        info["mapa"].update(estrellas=estrellas["total"], danser=estrellas)

    carpeta = Path(cfg.get("carpeta_videos") or base / "videos")
    hechos = list(carpeta.glob(nombre + ".*"))
    if not hechos:
        raise SystemExit(f"danser no dejó ningún video en {carpeta}")
    videos = [h for h in hechos if h.suffix.lower() == ".mp4"] or hechos

    carpeta = carpeta_replay(replay, cfg)
    salida = ruta_salida(info["mapa"], carpeta)
    clips = None
    if cfg.get("exportar_intro_outro"):
        clips = {"intro": ruta_libre(carpeta, "intro")}
        if con_outro:
            clips["outro"] = ruta_libre(carpeta, "outro")
    try:
        info["mapa"]["fuerzas"] = capturar_curva(replay, cfg, info["mapa"])
    except Exception as e:
        print(f"AVISO: no pude usar la gráfica de danser ({e}). Uso rosu-pp.")
    if con_outro:
        info["final"] = construir_resumen_final(info, log)

    try:
        aplicar_overlays(videos[0], info, salida, cfg, clips)
    except Exception:
        salida.unlink(missing_ok=True)
        if clips:
            for extra in clips.values():
                extra.unlink(missing_ok=True)
        raise
    for h in hechos:
        h.unlink(missing_ok=True)
    print("Listo:", salida)
    if clips:
        for extra in clips.values():
            print("Listo:", extra)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        raise SystemExit("Arrastra uno o varios .osr sobre render.bat")
    cfg = cargar_config()
    cfg["danser_dir"] = buscar_danser(cfg, RAIZ)
    print("danser:", cfg["danser_dir"])
    for r in args:
        ruta = Path(r)
        if not ruta.is_file():
            raise SystemExit(f"No encuentro el replay: {ruta}")
        if ruta.suffix.lower() != ".osr":
            raise SystemExit(f"Solo se aceptan archivos .osr: {ruta.name}")
    sesion = crear_sesion(cfg)
    for r in args:
        procesar_replay(r, cfg, sesion)


if __name__ == "__main__":
    main()
