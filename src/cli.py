"""Punto de entrada CLI: renderiza uno o varios replays (.osr) con intro y outro."""
import json
import re
import sys
import time
from pathlib import Path

from .danser import buscar_danser, buscar_programa, capturar_curva, construir_resumen_final, ejecutar, extraer_estrellas
from .osu_api import obtener_datos
from .overlay import OUTRO
from .video import aplicar_overlays

RAIZ = Path(__file__).resolve().parent.parent


def ruta_salida(mapa):
    """videos/Artista - Título [Dificultad].mp4, sin sobrescribir los anteriores."""
    nombre = f"{mapa['artista']} - {mapa['titulo']} [{mapa['dificultad']}]"
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre)[:150].rstrip(". ")
    carpeta = RAIZ / "videos"
    carpeta.mkdir(exist_ok=True)
    salida, n = carpeta / f"{nombre}.mp4", 2
    while salida.exists():
        salida, n = carpeta / f"{nombre} ({n}).mp4", n + 1
    return salida


def procesar_replay(replay, cfg):
    replay = Path(replay).resolve()
    print(f"\n== {replay.name}\nBuscando datos en osu!...")
    info = obtener_datos(replay, cfg)
    base = Path(cfg["danser_dir"])
    nombre = f"overlay_{int(time.time())}"
    orden = [buscar_programa(cfg, "danser-cli"), f"-replay={replay}", f"-out={nombre}"]
    perfil, con_outro = cfg.get("perfil_danser"), cfg.get("outro", True)
    temporal = base / "settings" / "overlay_render.json"
    if con_outro:
        perfil_base = base / "settings" / f"{perfil or 'default'}.json"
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

    salida = ruta_salida(info["mapa"])
    try:
        info["mapa"]["fuerzas"] = capturar_curva(replay, cfg, info["mapa"])
    except Exception as e:
        print(f"AVISO: no pude usar la gráfica de danser ({e}). Uso rosu-pp.")
    if con_outro:
        info["final"] = construir_resumen_final(info, log)

    aplicar_overlays(hechos[0], info, salida, cfg)
    for h in hechos:
        h.unlink(missing_ok=True)
    print("Listo:", salida)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        raise SystemExit("Arrastra uno o varios .osr sobre render.bat")
    cfg = json.loads((RAIZ / "config.json").read_text(encoding="utf-8-sig"))
    cfg["danser_dir"] = buscar_danser(cfg, RAIZ)
    print("danser:", cfg["danser_dir"])
    for r in args:
        procesar_replay(r, cfg)


if __name__ == "__main__":
    main()
