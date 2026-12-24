"""Punto de entrada CLI: renderiza uno o varios replays (.osr) con intro y outro."""
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from .danser import buscar_danser, buscar_programa, capturar_curva, construir_resumen_final, ejecutar, extraer_estrellas
from .osu_api import crear_sesion, obtener_datos
from .overlay import OUTRO, carpeta_plantilla, nombre_plantilla
from .video import aplicar_overlays

RAIZ = Path(__file__).resolve().parent.parent
# MAX_PATH clásico: 260 incluye el nulo final; la ruta usable mide como máximo 259.
MAX_RUTA = 259
MAX_COMPONENTE = 255
RESERVA_COPIA = len(" (2)")
MIN_RECONOCIBLE = 20
EXT_VIDEO = {".mp4", ".mkv", ".webm", ".avi", ".mov"}


def carpeta_salida(cfg):
    """Carpeta padre de los videos: carpeta_salida, o videos/ si está vacía."""
    indicada = str(cfg.get("carpeta_salida") or "").strip()
    carpeta = Path(indicada) if indicada else RAIZ / "videos"
    if not carpeta.is_absolute():
        carpeta = RAIZ / carpeta
    return carpeta


def nombre_seguro(texto, reserva="replay"):
    """Quita caracteres inválidos en Windows. El recorte por longitud va aparte."""
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(texto)).rstrip(". ")
    return nombre or reserva


def recortar_nombre(nombre, maximo, original=None):
    """Recorta un componente y, si lo acorta, añade una huella para no pisar otro replay."""
    nombre = nombre_seguro(nombre)
    original = nombre_seguro(original if original is not None else nombre)
    maximo = min(int(maximo), MAX_COMPONENTE)
    if maximo < 1:
        raise SystemExit("La carpeta de salida es demasiado larga para el límite de Windows.")
    if len(nombre) <= maximo:
        return nombre
    huella = hashlib.sha1(original.encode("utf-8")).hexdigest()[:8]
    sufijo = "_" + huella
    if maximo <= len(sufijo):
        return huella[:maximo]
    cuerpo = nombre[: maximo - len(sufijo)].rstrip(". ") or "r"
    return cuerpo + sufijo


def _cabe_ruta(ruta):
    ruta = Path(ruta)
    return len(str(ruta)) <= MAX_RUTA and len(ruta.name) <= MAX_COMPONENTE


def ajustar_nombres(padre, stem, base_archivo):
    """Acorta carpeta y, si hace falta, archivo para que la ruta quepa en Windows."""
    padre = Path(padre)
    stem, base_archivo = nombre_seguro(stem), nombre_seguro(base_archivo, "video")
    extra_archivo = len(".mp4") + RESERVA_COPIA
    disponible = MAX_RUTA - len(str(padre)) - 2
    if disponible < 1 + extra_archivo + 1:
        raise SystemExit(f"La carpeta de salida es demasiado larga para Windows ({padre}).")

    max_base_comp = MAX_COMPONENTE - extra_archivo
    largo_base = min(len(base_archivo), max_base_comp)
    largo_carpeta = min(len(stem), MAX_COMPONENTE)

    if largo_carpeta + largo_base + extra_archivo <= disponible:
        max_carpeta, max_base = largo_carpeta, largo_base
    else:
        # Primero se acorta la carpeta para conservar el nombre del video.
        hueco_carpeta = disponible - (largo_base + extra_archivo)
        if hueco_carpeta >= min(MIN_RECONOCIBLE, largo_carpeta):
            max_carpeta, max_base = min(largo_carpeta, hueco_carpeta), largo_base
        else:
            max_carpeta = min(largo_carpeta, MAX_COMPONENTE, max(1, disponible - extra_archivo - 1))
            max_carpeta = min(max_carpeta, max(min(MIN_RECONOCIBLE, largo_carpeta), disponible // 2))
            max_base = min(largo_base, max_base_comp, disponible - max_carpeta - extra_archivo)
            if max_base < 1:
                max_carpeta = min(largo_carpeta, max(1, disponible - extra_archivo - 1))
                max_base = max(1, disponible - max_carpeta - extra_archivo)

    return recortar_nombre(stem, max_carpeta, stem), recortar_nombre(base_archivo, max_base, base_archivo)


def carpeta_tiene_video(carpeta):
    """True si la carpeta existe y guarda al menos un video."""
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return False
    try:
        return any(h.is_file() and h.suffix.lower() in EXT_VIDEO for h in carpeta.iterdir())
    except OSError:
        return False


def _max_nombre_carpeta(padre, base_archivo):
    """Largo máximo de la carpeta del replay para que el video quepa en Windows."""
    padre = Path(padre)
    base_archivo = nombre_seguro(base_archivo, "video")
    extra = len(".mp4") + RESERVA_COPIA
    disponible = MAX_RUTA - len(str(padre)) - 2 - len(base_archivo) - extra
    return min(MAX_COMPONENTE, disponible)


def nombre_carpeta_con_sufijo(nombre, n, padre, base_archivo):
    """Añade (2), (3), etc. y acorta el nombre si la ruta no cabe en Windows."""
    nombre = nombre_seguro(nombre)
    if n <= 1:
        return nombre
    sufijo = f" ({n})"
    maximo = _max_nombre_carpeta(padre, base_archivo)
    if maximo < len(sufijo) + 1:
        raise SystemExit("La carpeta de salida es demasiado larga para el límite de Windows.")
    if len(nombre) + len(sufijo) <= maximo:
        return nombre + sufijo
    huella = ""
    cuerpo = nombre
    if len(nombre) >= 9 and nombre[-9] == "_" and all(c in "0123456789abcdef" for c in nombre[-8:]):
        huella = nombre[-9:]
        cuerpo = nombre[:-9]
    hueco = maximo - len(sufijo) - len(huella)
    if hueco < 1:
        return (nombre[: max(1, maximo - len(sufijo))].rstrip(". ") or "r") + sufijo
    return (cuerpo[:hueco].rstrip(". ") or "r") + huella + sufijo


def elegir_carpeta_replay(padre, nombre, base_archivo="video"):
    """Reutiliza la carpeta del .osr si está vacía o sin videos; si ya hay video, usa (2), (3), etc."""
    padre = Path(padre)
    n = 1
    while n < 10000:
        candidato = nombre_carpeta_con_sufijo(nombre, n, padre, base_archivo)
        carpeta = padre / candidato
        archivo = f"{nombre_seguro(base_archivo, 'video')} (2).mp4"
        if len(candidato) > MAX_COMPONENTE or not _cabe_ruta(carpeta / archivo):
            raise SystemExit(f"La ruta de salida supera el límite de Windows: {carpeta}")
        if not carpeta_tiene_video(carpeta):
            return carpeta
        n += 1
    raise SystemExit("No queda un nombre libre para la carpeta del replay.")


def carpeta_replay(replay, cfg, base_archivo="video"):
    """Carpeta del replay: videos/<nombre del .osr>/, o la siguiente libre si ya hay video."""
    padre = carpeta_salida(cfg)
    padre.mkdir(parents=True, exist_ok=True)
    padre = padre.resolve()
    nombre, base_archivo = ajustar_nombres(padre, Path(replay).stem, base_archivo)
    carpeta = elegir_carpeta_replay(padre, nombre, base_archivo)
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def ruta_libre(carpeta, nombre):
    """Ruta .mp4 dentro de la carpeta, sin sobrescribir: añade (2), (3), etc."""
    carpeta = Path(carpeta)
    nombre = nombre_seguro(nombre, "video")
    n = 1
    while True:
        candidato = nombre
        archivo = f"{candidato}.mp4" if n == 1 else f"{candidato} ({n}).mp4"
        while not _cabe_ruta(carpeta / archivo) and len(candidato) > 1:
            candidato = candidato[:-1].rstrip(". ") or "r"
            archivo = f"{candidato}.mp4" if n == 1 else f"{candidato} ({n}).mp4"
        salida = carpeta / archivo
        if not _cabe_ruta(salida):
            raise SystemExit(f"La ruta de salida supera el límite de Windows: {salida}")
        if not salida.exists():
            return salida
        n += 1


def ruta_salida(mapa, carpeta):
    """Artista - Título [Dificultad].mp4 en la carpeta del replay, sin sobrescribir."""
    nombre = nombre_seguro(f"{mapa['artista']} - {mapa['titulo']} [{mapa['dificultad']}]", "video")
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
    carpeta_plantilla(nombre_plantilla(cfg))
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

    base_video = nombre_seguro(
        f"{info['mapa']['artista']} - {info['mapa']['titulo']} [{info['mapa']['dificultad']}]",
        "video",
    )
    padre = carpeta_salida(cfg)
    padre.mkdir(parents=True, exist_ok=True)
    padre = padre.resolve()
    nombre_carpeta, base_video = ajustar_nombres(padre, replay.stem, base_video)
    carpeta = elegir_carpeta_replay(padre, nombre_carpeta, base_video)
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = ruta_libre(carpeta, base_video)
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
