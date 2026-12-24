"""Integración con danser: autodetección, render, estrellas/PP y curva de dificultad."""
import json
import re
import shutil
import struct
import subprocess
import time
from pathlib import Path

from .replay import normalizar_grado


def buscar_danser(cfg, raiz):
    """Usa danser_dir si sirve; si no, solo la carpeta danser/ del proyecto."""
    indicado = str(cfg.get("danser_dir") or "").strip()
    candidatos = []
    if indicado:
        ruta = Path(indicado)
        candidatos.append(ruta if ruta.is_absolute() else raiz / ruta)
    candidatos.append(raiz / "danser")
    vistos = set()
    for c in candidatos:
        c = c.resolve()
        if c in vistos:
            continue
        vistos.add(c)
        if (c / "danser-cli.exe").exists():
            return str(c)
    raise SystemExit(
        f"No encuentro danser. Indica danser_dir en config.json o copia su carpeta en {raiz / 'danser'}"
    )


def buscar_programa(cfg, nombre):
    base = Path(cfg["danser_dir"])
    for c in (base / f"{nombre}.exe", base / "ffmpeg" / f"{nombre}.exe", base / "ffmpeg" / "bin" / f"{nombre}.exe"):
        if c.exists():
            return str(c)
    encontrado = shutil.which(nombre)
    if not encontrado:
        raise SystemExit(f"No encuentro {nombre}. Revisa danser_dir en config.json.")
    return encontrado


def ejecutar(orden, base):
    """Ejecuta danser mostrando su salida y la devuelve como texto."""
    from . import control

    control.comprobar()
    p = subprocess.Popen(
        orden, cwd=base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        creationflags=control.SIN_VENTANA,
    )
    control.registrar(p)
    lineas = []
    try:
        for linea in p.stdout:
            control.comprobar()
            print(linea, end="")
            lineas.append(linea)
            avance = re.search(r"Progress:\s+(\d+)%", linea)
            if avance:
                control.avance_etapa(int(avance.group(1)) / 100, "Renderizando la partida")
        codigo = p.wait()
    finally:
        control.olvidar(p)
    if control.cancelado():
        raise control.Cancelado("Render cancelado.")
    if codigo:
        raise RuntimeError("danser terminó con error")
    return "".join(lineas)


def extraer_estrellas(log):
    bloque = re.search(r"Stars:(.*?)SS PP:(.*?Total:\s+[\d.]+)", log, re.S)
    if not bloque:
        return {}
    s = {k.lower(): float(v) for k, v in re.findall(r"(Aim|Speed|Reading|Total):\s+([\d.]+)", bloque[1])}
    s["pp"] = float(re.search(r"Total:\s+([\d.]+)", bloque[2])[1])
    return s


def construir_resumen_final(info, log):
    """Junta replay, datos de danser (grado y pp) y top plays (con puesto) para la outro."""
    f, mapa = dict(info["play"]), info["mapa"]
    filas = ([c.strip() for c in re.split(r"[\u2502\u2503|]", l)][1:-1] for l in log.splitlines())
    fila = next((c for c in filas if len(c) == 13 and c[0].isdigit()), None)
    if fila:
        try:
            f.update(grado=normalizar_grado(fila[4]), pp=float(fila[12]))
        except (TypeError, ValueError):
            fila = None
    if not fila:  # respaldo aproximado
        f.update(
            pp=0,
            grado=(
                "SS" if f["acc"] == 100 else
                "S" if f["acc"] >= 95 and not f["miss"] else
                "A" if f["acc"] >= 90 else
                "B" if f["acc"] >= 80 else "C"
            ),
        )
    otras = [x for x in info["top"] if x["mapa_id"] != mapa.get("id")]
    pos = sum(x["pp"] > f["pp"] for x in otras)
    ini = max(0, min(pos - 3, len(otras) - 5))
    sin_perfil = info["jugador"].get("sin_perfil")
    fuera = len(info["top"]) >= 100 and pos >= len(otras)
    actual = dict(
        titulo=mapa["titulo"], mini=mapa["miniatura"], grado=f["grado"], pp=f["pp"],
        mods=f["mods"], hace=f["hace"], actual=True,
        puesto="" if sin_perfil else (">100" if fuera else f"#{pos + 1}"),
    )
    antes = [dict(x, puesto=f"#{idx}") for idx, x in enumerate(otras[ini:pos], ini + 1)]
    despues = [dict(x, puesto=f"#{idx}") for idx, x in enumerate(otras[pos:ini + 5], pos + 2)]
    f.update(
        top=antes + [actual] + despues,
        plata=bool({"HD", "FL"} & set(f["mods"])),
        max_combo=mapa.get("max_combo"),
        ss_pp=mapa.get("danser", {}).get("pp"),
        fondo=mapa.get("fondo"),
    )
    return f


def capturar_curva(replay, cfg, mapa):
    """Captura la gráfica de dificultad de danser (blanco sobre negro) y la mide columna a columna."""
    base = Path(cfg["danser_dir"])
    if "[HitObjects]" not in mapa.get("osu", ""):
        raise RuntimeError("el archivo del mapa no tiene HitObjects")
    tiempos = [
        int(float(l.split(",")[2]))
        for l in mapa["osu"].split("[HitObjects]")[1].split()
        if l.count(",") >= 4
    ]
    if not tiempos:
        raise RuntimeError("el mapa no tiene hit objects")
    perfil_base = base / "settings" / f"{cfg.get('perfil_danser') or 'default'}.json"
    if not perfil_base.is_file():
        raise RuntimeError(f"no encuentro el perfil de danser: {perfil_base.name}")
    ajustes = json.loads(perfil_base.read_text(encoding="utf-8-sig"))
    hud, campo = ajustes["Gameplay"], ajustes["Playfield"]
    for v in hud.values():
        if isinstance(v, dict):
            for clave in ("Show", "Enabled"):
                if clave in v:
                    v[clave] = False
    hud.update(Statistics=[], ShowWarningArrows=False)
    blanco = {"Hue": 0, "Saturation": 0, "Value": 1}
    hud["StrainGraph"].update(
        Show=True, Opacity=1, XPosition=0, YPosition=0, Align="TopLeft",
        Width=600, Height=200, BgColor=blanco, FgColor=blanco,
    )
    hud["StrainGraph"]["Outline"]["Show"] = False
    campo["Background"]["Dim"] = {"Intro": 1, "Normal": 1, "Breaks": 1}
    campo["Background"]["Triangles"]["Enabled"] = False
    campo["SeizureWarning"]["Enabled"] = False

    perfil = base / "settings" / "overlay_grafica.json"
    nombre = f"overlay_graf_{int(time.time())}"
    perfil.write_text(json.dumps(ajustes), encoding="utf-8")
    try:
        ejecutar([
            buscar_programa(cfg, "danser-cli"), f"-replay={replay}", "-settings=overlay_grafica",
            f"-ss={max(0.5, tiempos[0] / 1000 - 1.5):.2f}", f"-out={nombre}",
        ], base)
    finally:
        perfil.unlink(missing_ok=True)

    foto = base / "screenshots" / f"{nombre}.png"
    try:
        if not foto.is_file():
            raise RuntimeError("danser no dejó la captura de la gráfica")
        with open(foto, "rb") as f:  # el alto está en la cabecera PNG; el ffprobe de danser no lee PNG
            cabecera = f.read(24)
        if len(cabecera) < 24:
            raise RuntimeError("la captura de la gráfica está incompleta")
        alto = struct.unpack(">II", cabecera[16:])[1]
        escala = alto / 768
        w, h = round(600 * escala), round(200 * escala)
        import imageio_ffmpeg
        from . import control
        px = control.correr([
            imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(foto),
            "-vf", f"crop={w}:{h}:0:0,format=gray", "-f", "rawvideo", "-",
        ], capturar=True, binario=True)
        umbral = max(40, max(px) * 0.5)
        v = [sum(px[y * w + x] > umbral for y in range(h)) / h for x in range(w)]
        if max(v) < 0.15 or min(v) > 0.9:
            raise RuntimeError("la captura no muestra la gráfica")
        vel = 1.5 if mapa["mods_bits"] & 64 else 0.75 if mapa["mods_bits"] & 256 else 1
        return {"total": v, "inicio": tiempos[0] / vel, "fin": tiempos[-1] / vel}
    finally:
        foto.unlink(missing_ok=True)
