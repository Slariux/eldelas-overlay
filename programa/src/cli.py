"""Punto de entrada CLI: renderiza uno o varios replays (.osr) con intro y outro."""
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import control
from .danser import (
    buscar_danser, buscar_programa, capturar_curva, construir_resumen_final, ejecutar,
    extraer_estrellas, pp_replay_oculto,
)
from .osu_api import crear_sesion, obtener_datos, pp_publicado
from .overlay import OUTRO, carpeta_plantilla, nombre_plantilla
from .replay import leer_replay
from .video import aplicar_overlays, exportar_vista_previa

RAIZ = Path(__file__).resolve().parent.parent.parent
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


CONFIG_POR_DEFECTO = {
    "danser_dir": "",
    "client_id": "",
    "client_secret": "",
    "perfil_danser": "",
    "carpeta_videos": "",
    "carpeta_salida": "",
    "congelar_inicio": False,
    "outro": True,
    "exportar_intro_outro": False,
    "plantilla": "neon",
    "codificador": "auto",
}


def _escribir_config(cfg):
    (RAIZ / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def guardar_opciones(plantilla, exportar_intro_outro):
    """Guarda plantilla y exportación sin borrar las demás claves de config.json."""
    cfg = cargar_config(permitir_falta=True)
    cfg["plantilla"] = str(plantilla or "neon").strip() or "neon"
    cfg["exportar_intro_outro"] = bool(exportar_intro_outro)
    _escribir_config(cfg)
    return cfg


def guardar_configuracion(cambios):
    """Guarda todas las opciones de la ventana. Avisa si falta un dato obligatorio."""
    cfg = cargar_config(permitir_falta=True)
    cfg.update(cambios)
    faltan = []
    if not str(cfg.get("client_id") or "").strip():
        faltan.append("client id")
    if not str(cfg.get("client_secret") or "").strip():
        faltan.append("client secret")
    if faltan:
        raise SystemExit("Falta " + " y ".join(faltan) + ". Pégalos en Configuración y vuelve a guardar.")
    modo = str(cfg.get("codificador") or "auto").strip().lower() or "auto"
    if modo not in ("auto", "cpu"):
        raise SystemExit("El codificador tiene que ser auto o cpu.")
    cfg["client_id"] = str(cfg.get("client_id") or "").strip()
    cfg["client_secret"] = str(cfg.get("client_secret") or "").strip()
    cfg["danser_dir"] = str(cfg.get("danser_dir") or "").strip()
    cfg["perfil_danser"] = str(cfg.get("perfil_danser") or "").strip()
    cfg["carpeta_videos"] = str(cfg.get("carpeta_videos") or "").strip()
    cfg["carpeta_salida"] = str(cfg.get("carpeta_salida") or "").strip()
    cfg["plantilla"] = str(cfg.get("plantilla") or "neon").strip() or "neon"
    cfg["codificador"] = modo
    cfg["congelar_inicio"] = bool(cfg.get("congelar_inicio"))
    cfg["outro"] = bool(cfg.get("outro", True))
    cfg["exportar_intro_outro"] = bool(cfg.get("exportar_intro_outro"))
    _escribir_config(cfg)
    return cfg


def texto_publicacion(info):
    """Texto con jugador, mapa y resultado, listo para copiar al publicar."""
    jugador = info.get("jugador") or {}
    mapa = info.get("mapa") or {}
    play = info.get("final") or info.get("play") or {}
    mods = play.get("mods") or mapa.get("mods") or []
    if isinstance(mods, str):
        mods_txt = mods
    else:
        mods_txt = " ".join(mods) if mods else "NM"
    lineas = [
        str(jugador.get("nombre") or "jugador"),
        f"{mapa.get('artista', '')} - {mapa.get('titulo', '')} [{mapa.get('dificultad', '')}]".strip(" -"),
    ]
    if mapa.get("mapper"):
        lineas.append(f"Mapeado por {mapa['mapper']}")
    resultado = []
    if play.get("grado"):
        resultado.append(str(play["grado"]))
    if play.get("pp"):
        resultado.append(f"{round(play['pp'])}pp")
    if play.get("acc") is not None:
        resultado.append(f"{float(play['acc']):.2f}%")
    if play.get("combo") is not None:
        combo = f"{play['combo']}x"
        if play.get("max_combo"):
            combo = f"{play['combo']}/{play['max_combo']}x"
        resultado.append(combo)
    resultado.append(mods_txt)
    lineas.append(" · ".join(resultado))
    if play.get("score") is not None:
        lineas.append(
            f"Score {play['score']} · 300: {play.get('n300', 0)} · 100: {play.get('n100', 0)} · "
            f"50: {play.get('n50', 0)} · miss: {play.get('miss', 0)}"
        )
    return "\n".join(lineas) + "\n"


def limpiar_salida_danser(carpeta, nombre):
    """Borra el video temporal de danser y su carpeta _temp si el render se corta."""
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return
    for _ in range(8):
        pendientes = list(carpeta.glob(nombre + "*"))
        if not pendientes:
            return
        for h in pendientes:
            try:
                if h.is_dir():
                    shutil.rmtree(h)
                else:
                    h.unlink(missing_ok=True)
            except OSError:
                pass
        time.sleep(0.25)


def guardar_texto(video, info):
    """Escribe el texto de publicación junto al video, con el mismo nombre."""
    video = Path(video)
    destino = video.with_suffix(".txt")
    if not _cabe_ruta(destino):
        destino = video.parent / "publicacion.txt"
    destino.write_text(texto_publicacion(info), encoding="utf-8")
    print("Listo:", destino)
    return destino


def cargar_config(permitir_falta=False):
    ruta = RAIZ / "config.json"
    if not ruta.is_file():
        if permitir_falta:
            return dict(CONFIG_POR_DEFECTO)
        raise SystemExit("Falta config.json. Abre la ventana con render.bat y guarda client id y client secret en Configuración.")
    try:
        cfg = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise SystemExit("config.json no es un JSON válido.")
    if not isinstance(cfg, dict):
        raise SystemExit("config.json debe ser un objeto JSON.")
    if permitir_falta:
        base = dict(CONFIG_POR_DEFECTO)
        base.update(cfg)
        return base
    return cfg


def procesar_replay(replay, cfg, sesion=None):
    replay = Path(replay).resolve()
    if not replay.is_file():
        raise SystemExit(f"No encuentro el replay: {replay}")
    if replay.suffix.lower() != ".osr":
        raise SystemExit(f"Solo se aceptan archivos .osr: {replay.name}")
    carpeta_plantilla(nombre_plantilla(cfg))
    print(f"\n== {replay.name}\nBuscando datos en osu!...")
    control.etapa(0.02, 0.06, "Buscando datos en osu!")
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
    control.etapa(0.08, 0.37, "Renderizando la partida")
    try:
        log = ejecutar(orden, base)
    except Exception:
        limpiar_salida_danser(Path(cfg.get("carpeta_videos") or base / "videos"), nombre)
        raise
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
    control.etapa(0.46, 0.06, "Capturando la gráfica")
    try:
        info["mapa"]["fuerzas"] = capturar_curva(replay, cfg, info["mapa"])
    except control.Cancelado:
        limpiar_salida_danser(Path(cfg.get("carpeta_videos") or base / "videos"), nombre)
        raise
    except Exception as e:
        print(f"AVISO: no pude usar la gráfica de danser ({e}). Uso rosu-pp.")
    if con_outro:
        info["final"] = construir_resumen_final(info, log)

    control.etapa(0.52, 0.46, "Armando intro y outro")
    try:
        aplicar_overlays(videos[0], info, salida, cfg, clips)
    except Exception:
        salida.unlink(missing_ok=True)
        if clips:
            for extra in clips.values():
                extra.unlink(missing_ok=True)
        limpiar_salida_danser(Path(cfg.get("carpeta_videos") or base / "videos"), nombre)
        raise
    limpiar_salida_danser(Path(cfg.get("carpeta_videos") or base / "videos"), nombre)
    print("Listo:", salida)
    guardar_texto(salida, info)
    if clips:
        for extra in clips.values():
            print("Listo:", extra)
    return carpeta


def _pp_vista_previa(replay, cfg, sesion, info):
    """PP real de la vista previa: primero el score publicado, si no danser oculto."""
    _md5, nombre, mods, play = leer_replay(replay)
    try:
        publicado = pp_publicado(sesion, nombre, info["mapa"].get("id"), play, mods)
    except Exception as e:
        print(f"AVISO: no pude leer el pp publicado ({e}).")
        publicado = None
    if publicado is not None:
        print(f"PP publicado: {publicado:.3f}")
        return publicado
    print("El score no está publicado. Calculo el pp con danser, sin ventana y sin video.")
    local = dict(cfg)
    local["danser_dir"] = buscar_danser(local, RAIZ)
    return pp_replay_oculto(replay, local)


def generar_vista_previa(replay, cfg, sesion=None):
    """Genera intro y outro del replay sin renderizar la partida con danser."""
    replay = Path(replay).resolve()
    if not replay.is_file():
        raise SystemExit(f"No encuentro el replay: {replay}")
    if replay.suffix.lower() != ".osr":
        raise SystemExit(f"Solo se aceptan archivos .osr: {replay.name}")
    carpeta_plantilla(nombre_plantilla(cfg))
    print(f"\n== Vista previa: {replay.name}\nBuscando datos en osu!...")
    control.etapa(0.02, 0.10, "Buscando datos en osu!")
    info = obtener_datos(replay, cfg, sesion)
    control.etapa(0.12, 0.08, "Calculando el pp")
    info["play"]["pp"] = _pp_vista_previa(replay, cfg, sesion, info)
    control.etapa(0.20, 0.78, "Dibujando la vista previa")
    info["final"] = construir_resumen_final(info, "")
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
    intro = ruta_libre(carpeta, "intro")
    outro = ruta_libre(carpeta, "outro") if cfg.get("outro", True) else None
    try:
        exportar_vista_previa(info, intro, outro, cfg)
    except Exception:
        intro.unlink(missing_ok=True)
        if outro:
            outro.unlink(missing_ok=True)
        raise
    print("Listo:", intro)
    if outro:
        print("Listo:", outro)
    texto = carpeta / f"{base_video}.txt"
    if not _cabe_ruta(texto):
        texto = carpeta / "publicacion.txt"
    texto.write_text(texto_publicacion(info), encoding="utf-8")
    print("Listo:", texto)
    return carpeta


def procesar_cola(rutas, cfg, sesion=None, vista_previa=False):
    """Procesa varios .osr. Un fallo no detiene el resto."""
    resultados = []
    total = len(rutas)
    for i, ruta in enumerate(rutas, 1):
        print(f"\nCola {i}/{total}: {Path(ruta).name}")
        try:
            if vista_previa:
                generar_vista_previa(ruta, cfg, sesion)
            else:
                procesar_replay(ruta, cfg, sesion)
            resultados.append((str(ruta), True, ""))
            print(f"Cola {i}/{total}: terminó")
        except control.Cancelado:
            raise
        except (Exception, SystemExit) as e:
            resultados.append((str(ruta), False, str(e)))
            print(f"Cola {i}/{total}: falló ({e})")
    print("\nResumen de la cola:")
    for ruta, ok, error in resultados:
        nombre = Path(ruta).name
        if ok:
            print(f"  terminó: {nombre}")
        else:
            print(f"  falló: {nombre} ({error})")
    return resultados


def mostrar_error_ventana(error):
    """Muestra el fallo de arranque aunque la ventana se haya abierto sin consola."""
    if isinstance(error, SystemExit):
        texto = error.code if isinstance(error.code, str) else "La ventana no pudo abrirse."
    else:
        texto = str(error).strip() or "La ventana no pudo abrirse."
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(texto), "eldelas overlay", 0x10)
    except Exception:
        sys.stderr.write(str(texto) + "\n")


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    vista_previa = "--vista-previa" in args
    args = [a for a in args if a != "--vista-previa"]
    if not args:
        try:
            from .ventana import abrir_ventana
            abrir_ventana()
        except SystemExit as e:
            if e.code not in (None, 0):
                mostrar_error_ventana(e)
            raise
        except Exception as e:
            mostrar_error_ventana(e)
            raise SystemExit(1)
        return
    cfg = cargar_config()
    if not vista_previa:
        cfg["danser_dir"] = buscar_danser(cfg, RAIZ)
        print("danser:", cfg["danser_dir"])
    sesion = crear_sesion(cfg)
    resultados = procesar_cola(args, cfg, sesion, vista_previa=vista_previa)
    if any(not ok for _, ok, _ in resultados):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
