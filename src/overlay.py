"""Renderizado paralelo de cuadros HTML (intro y outro) con Playwright."""
import base64
import hashlib
import hmac
import io
import os
import re
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

DURACION = 4.3
OUTRO = 5.0
FPS = 60

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLAS = RAIZ / "templates"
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


def abrir_pagina(p, ancho, pagina="intro.html"):
    nav = p.chromium.launch()
    pag = nav.new_page(viewport={"width": 1456, "height": 819}, device_scale_factor=ancho / 1456)
    pag.goto((PLANTILLAS / pagina).as_uri())
    if pagina != "intro.html":  # reutiliza la paleta extraída de intro.html
        intro = (PLANTILLAS / "intro.html").read_text(encoding="utf-8")
        paleta = re.search(r"// Toma el tono.*?(?=\nlet ritmo)", intro, re.S)
        if not paleta:
            raise RuntimeError("No pude reutilizar la paleta de intro.html")
        pag.add_script_tag(content=paleta[0])
    return nav, pag


def _renderizar_tanda(info, carpeta, ancho, primero, paso, pagina, duracion):
    """Dibuja los cuadros primero, primero+paso, ... en su propio proceso Chromium."""
    with sync_playwright() as p:
        nav, pag = abrir_pagina(p, ancho, pagina)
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


def renderizar_cuadros(info, carpeta, ancho, pagina, duracion):
    n = max(1, min(4, os.cpu_count() or 1))
    total, inicio = round(duracion * FPS), time.time()
    with ProcessPoolExecutor(n) as grupo:
        trabajos = [
            grupo.submit(_renderizar_tanda, info, carpeta, ancho, k, n, pagina, duracion)
            for k in range(n)
        ]
        while not all(t.done() for t in trabajos):
            print(f"\r  cuadro {len(list(carpeta.glob('*.png')))}/{total}", end="", flush=True)
            time.sleep(1)
        for t in trabajos:
            t.result()
    print(f"\r  {total} cuadros en {time.time() - inicio:.0f} s")


def generar_intro(info, carpeta, ancho):
    mapa = info["mapa"]
    if str(mapa.get("cover")).startswith("http"):  # copia local para leer sus colores sin CORS
        r = requests.get(mapa["cover"], timeout=30)
        if r.ok:
            mapa["muestra"] = "data:image/jpeg;base64," + base64.b64encode(r.content).decode()
    osu = mapa.pop("osu", None)
    if not mapa.get("fuerzas"):  # respaldo si falla la captura de danser
        with sync_playwright() as p:
            nav, pag = abrir_pagina(p, ancho)
            mapa["fuerzas"] = pag.evaluate(CALCULO_STRAINS, [*obtener_rosu(), osu, mapa["mods_bits"]])
            nav.close()
    renderizar_cuadros(info, carpeta, ancho, "intro.html", DURACION)
