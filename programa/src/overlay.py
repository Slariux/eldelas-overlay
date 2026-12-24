"""Renderizado paralelo de cuadros HTML (intro y outro) con Playwright."""
import base64
import hashlib
import hmac
import io
import multiprocessing
import os
import re
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

DURACION = 4.3
OUTRO = 5.0
FPS = 60

RAIZ = Path(__file__).resolve().parent.parent.parent
PLANTILLAS = RAIZ / "programa" / "templates"
PLANTILLA_POR_DEFECTO = "neon"
CACHE_ROSU = RAIZ / "cache" / "rosu"
ROSU_TGZ = "https://registry.npmjs.org/rosu-pp-js/-/rosu-pp-js-4.0.1.tgz"
# Integridad SHA-512 publicada por npm para rosu-pp-js 4.0.1
ROSU_SHA512 = "yEjhglfSrDVV3aBkd61RgaMqdKbLIX3225gkHS67+IboVZwC2PCmbDl7yaBDV4CSQTtkEEhWIpwdhHTJnoVOcQ=="

CALCULO_STRAINS = """([js, wasm, osu, mods]) => {
  const bytes = Uint8Array.from(atob(wasm), c => c.charCodeAt(0));
  const pedir = n => n === 'util' ? {TextDecoder, TextEncoder, inspect: {custom: Symbol()}}
    : n === 'fs' ? {readFileSync: () => bytes} : {join: () => ''};
  const module = {exports: {}};
  new Function('module', 'exports', 'require', '__dirname', js)(module, module.exports, pedir, '');
  const mapa = new module.exports.Beatmap(osu);
  const s = new module.exports.Difficulty({mods}).strains(mapa);
  return {aim: Array.from(s.aim), speed: Array.from(s.speed), paso: s.sectionLength};
}"""


def obtener_rosu():
    """Calculadora de dificultad rosu-pp (respaldo); se descarga una sola vez en cache/rosu."""
    js, wasm = CACHE_ROSU / "rosu_pp_js.js", CACHE_ROSU / "rosu_pp_js_bg.wasm"
    if not (js.exists() and wasm.exists()):
        r = requests.get(ROSU_TGZ, timeout=60)
        r.raise_for_status()
        digest = base64.b64encode(hashlib.sha512(r.content).digest()).decode()
        if not hmac.compare_digest(digest, ROSU_SHA512):
            raise RuntimeError("El paquete de rosu-pp no coincide con el checksum esperado.")
        CACHE_ROSU.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(r.content)) as t:
            for destino in (js, wasm):
                extraido = t.extractfile("package/" + destino.name)
                if extraido is None:
                    raise RuntimeError("El paquete de rosu-pp no trae la calculadora esperada.")
                destino.write_bytes(extraido.read())
    return js.read_text(encoding="utf-8"), base64.b64encode(wasm.read_bytes()).decode()


def nombre_plantilla(cfg=None):
    """Nombre de la plantilla: la de config, o neon si falta la clave."""
    if not cfg:
        return PLANTILLA_POR_DEFECTO
    nombre = str(cfg.get("plantilla") or "").strip()
    return nombre or PLANTILLA_POR_DEFECTO


def listar_plantillas():
    """Nombres de carpetas en programa/templates/ que tienen intro.html y outro.html."""
    if not PLANTILLAS.is_dir():
        return [PLANTILLA_POR_DEFECTO]
    nombres = []
    for carpeta in sorted(PLANTILLAS.iterdir()):
        if carpeta.is_dir() and (carpeta / "intro.html").is_file() and (carpeta / "outro.html").is_file():
            nombres.append(carpeta.name)
    return nombres or [PLANTILLA_POR_DEFECTO]


def carpeta_plantilla(nombre=None):
    """Carpeta programa/templates/<nombre>/ con intro.html y outro.html."""
    nombre = str(nombre or PLANTILLA_POR_DEFECTO).strip() or PLANTILLA_POR_DEFECTO
    if not re.fullmatch(r"[A-Za-z0-9_-]+", nombre):
        raise SystemExit(
            f"El nombre de plantilla '{nombre}' no es válido. Usa solo letras, números, guion o guion bajo."
        )
    carpeta = PLANTILLAS / nombre
    faltan = [archivo for archivo in ("intro.html", "outro.html") if not (carpeta / archivo).is_file()]
    if not carpeta.is_dir() or faltan:
        raise SystemExit(
            f"No encuentro la plantilla '{nombre}'. "
            f"Crea la carpeta programa/templates/{nombre}/ con intro.html y outro.html, "
            f"o pon \"plantilla\": \"neon\" en config.json."
        )
    return carpeta


def abrir_pagina(p, ancho, pagina="intro.html", plantilla=None):
    carpeta = carpeta_plantilla(plantilla)
    nav = p.chromium.launch()
    pag = nav.new_page(viewport={"width": 1456, "height": 819}, device_scale_factor=ancho / 1456)
    pag.goto((carpeta / pagina).as_uri())
    if pagina != "intro.html":  # reutiliza la paleta de intro.html si esa plantilla la trae
        intro = (carpeta / "intro.html").read_text(encoding="utf-8")
        paleta = re.search(r"// Toma el tono.*?(?=\nlet ritmo)", intro, re.S)
        if paleta:
            pag.add_script_tag(content=paleta[0])
    return nav, pag


def _renderizar_tanda(info, carpeta, ancho, primero, paso, pagina, duracion, plantilla=None):
    """Dibuja los cuadros primero, primero+paso, ... en su propio proceso Chromium."""
    with sync_playwright() as p:
        nav, pag = abrir_pagina(p, ancho, pagina, plantilla)
        pag.evaluate("d => init(d)", info)
        cdp = pag.context.new_cdp_session(pag)
        cdp.send("Emulation.setDeviceMetricsOverride", {
            "width": 1456, "height": 819, "deviceScaleFactor": ancho / 1456, "mobile": False,
        })
        cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        for i in range(primero, round(duracion * FPS), paso):
            pag.evaluate("t => render(t)", i / FPS)
            foto = cdp.send("Page.captureScreenshot", {
                "format": "png", "optimizeForSpeed": True,
                "clip": {"x": 0, "y": 0, "width": 1456, "height": 819, "scale": 1},
                "captureBeyondViewport": False,
            })
            (carpeta / f"{i:04d}.png").write_bytes(base64.b64decode(foto["data"]))
        nav.close()


def renderizar_cuadros(info, carpeta, ancho, pagina, duracion, plantilla=None):
    from . import control

    n = max(1, min(4, os.cpu_count() or 1))
    total, inicio = round(duracion * FPS), time.time()
    # Los trabajadores no deben abrir consolas vacías si la ventana corre sin consola.
    if sys.platform == "win32" and sys.executable.lower().endswith("python.exe"):
        candidato = sys.executable[:-10] + "pythonw.exe"
        if Path(candidato).is_file():
            multiprocessing.set_executable(candidato)
    grupo = ProcessPoolExecutor(n)
    try:
        trabajos = [
            grupo.submit(_renderizar_tanda, info, carpeta, ancho, k, n, pagina, duracion, plantilla)
            for k in range(n)
        ]
        while not all(t.done() for t in trabajos):
            control.comprobar()
            hechos = len(list(carpeta.glob("*.png")))
            print(f"\r  cuadro {hechos}/{total}", end="", flush=True)
            control.avance_etapa(hechos / max(total, 1))
            time.sleep(0.3)
        for t in trabajos:
            t.result()
    except control.Cancelado:
        grupo.shutdown(wait=False, cancel_futures=True)
        import multiprocessing
        for hijo in multiprocessing.active_children():
            control.matar_arbol(hijo.pid)
        raise
    else:
        grupo.shutdown(wait=True)
    print(f"\r  {total} cuadros en {time.time() - inicio:.0f} s")


def generar_intro(info, carpeta, ancho, plantilla=None):
    mapa = info["mapa"]
    if str(mapa.get("cover")).startswith("http"):  # copia local para leer sus colores sin CORS
        r = requests.get(mapa["cover"], timeout=30)
        if r.ok:
            mapa["muestra"] = "data:image/jpeg;base64," + base64.b64encode(r.content).decode()
    osu = mapa.pop("osu", None)
    if not mapa.get("fuerzas"):  # respaldo si falla la captura de danser
        with sync_playwright() as p:
            nav, pag = abrir_pagina(p, ancho, "intro.html", plantilla)
            mapa["fuerzas"] = pag.evaluate(CALCULO_STRAINS, [*obtener_rosu(), osu, mapa["mods_bits"]])
            nav.close()
    renderizar_cuadros(info, carpeta, ancho, "intro.html", DURACION, plantilla)
