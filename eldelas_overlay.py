"""Renderiza replays con danser y les pone una intro estilo CPOL."""
import base64, hashlib, zipfile, io, json, lzma, os, re, tarfile, shutil, struct, subprocess, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from datetime import datetime, timedelta, timezone
import requests
from playwright.sync_api import sync_playwright

AQUI = Path(__file__).resolve().parent
PLANTILLAS = AQUI / "templates"
CACHE_ROSU = AQUI / "cache" / "rosu"
DURACION, FPS, OUTRO = 4.3, 60, 5.0
API = "https://osu.ppy.sh/api/v2"
MODS = [(1,"NF"),(2,"EZ"),(8,"HD"),(16,"HR"),(32,"SD"),(64,"DT"),(256,"HT"),(512,"NC"),(1024,"FL")]

def siglas(mods):
    return [n for v, n in MODS if mods & v and not (n == "DT" and mods & 512) and not (n == "SD" and mods & 16384)]

def hace(fecha):
    seg = max(0, (datetime.now(timezone.utc) - fecha).total_seconds())
    for largo, u in ((31536000, "y"), (2592000, "mo"), (86400, "d"), (3600, "h"), (60, "min")):
        if seg >= largo: return f"{int(seg // largo)}{u}"
    return "now"

def grado(g):
    g = g.upper()
    return "SS" if g.startswith(("SS", "X")) else g[:1]

def final_de_la_play(info, log):
    """Junta replay, datos de danser (grado y pp) y tus top plays para la outro."""
    f, mapa = dict(info["play"]), info["mapa"]
    filas = ([c.strip() for c in re.split(r"[\u2502\u2503|]", l)][1:-1] for l in log.splitlines())
    fila = next((c for c in filas if len(c) == 13 and c[0].isdigit()), None)
    if fila: f.update(grado=grado(fila[4]), pp=float(fila[12]))
    else:  # respaldo aproximado
        total = max(1, f["n300"] + f["n100"] + f["n50"] + f["miss"])
        f.update(pp=0, grado="SS" if f["acc"] == 100 else "S" if f["acc"] >= 95 and not f["miss"] else "A" if f["acc"] >= 90 else "B" if f["acc"] >= 80 else "C")
    otras = [x for x in info["top"] if x["mapa_id"] != mapa.get("id")]
    pos = sum(x["pp"] > f["pp"] for x in otras)
    ini = max(0, min(pos - 3, len(otras) - 5))
    sin_perfil = info["jugador"].get("sin_perfil")
    fuera = len(info["top"]) >= 100 and pos >= len(otras)
    actual = dict(titulo=mapa["titulo"], mini=mapa["miniatura"], grado=f["grado"], pp=f["pp"],
                  mods=f["mods"], hace=f["hace"], actual=True,
                  puesto="" if sin_perfil else (">100" if fuera else f"#{pos + 1}"))
    antes = [dict(x, puesto=f"#{idx}") for idx, x in enumerate(otras[ini:pos], ini + 1)]
    despues = [dict(x, puesto=f"#{idx}") for idx, x in enumerate(otras[pos:ini+5], pos + 2)]
    f.update(top=antes + [actual] + despues, plata=bool({"HD", "FL"} & set(f["mods"])),
             max_combo=mapa.get("max_combo"), ss_pp=mapa.get("danser", {}).get("pp"), fondo=mapa.get("fondo"))
    return f

def leer_replay(ruta):
    with open(ruta, "rb") as f:
        def num(fmt): return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
        def texto():
            if f.read(1) != b"\x0b": return ""
            largo = desp = 0
            while True:
                b = f.read(1)[0]; largo |= (b & 127) << desp; desp += 7
                if b < 128: return f.read(largo).decode("utf-8")
        if num("<B") != 0: raise SystemExit("Solo sirve para osu!standard.")
        num("<i"); md5 = texto(); jugador = texto(); texto()
        n300, n100, n50, _, _, miss = (num("<H") for _ in range(6))
        score, combo = num("<i"), num("<H"); num("<B"); mods = num("<i"); texto()
        fecha = datetime(1, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=num("<q") // 10)
        acc = 100 * (300*n300 + 100*n100 + 50*n50) / max(1, 300*(n300+n100+n50+miss))
        return md5, jugador, mods, dict(n300=n300, n100=n100, n50=n50, miss=miss, score=score,
            combo=combo, acc=acc, hace=hace(fecha), mods=siglas(mods))

def ajustar(mapa, mods):
    ar, od, cs, hp = mapa["ar"], mapa["accuracy"], mapa["cs"], mapa["drain"]
    if mods & 16: ar, od, hp, cs = min(ar*1.4,10), min(od*1.4,10), min(hp*1.4,10), min(cs*1.3,10)
    if mods & 2: ar, od, hp, cs = ar/2, od/2, hp/2, cs/2
    vel = 1.5 if mods & (64|512) else 0.75 if mods & 256 else 1
    ar_ms = (1200 + 120*(5-ar) if ar < 5 else 1200 - 150*(ar-5)) / vel
    od_ms = (80 - 6*od) / vel
    ar = 5 + (1200-ar_ms)/(120 if ar_ms > 1200 else 150)
    return dict(ar=ar, od=(80-od_ms)/6, cs=cs, hp=hp, ar_ms=round(ar_ms),
                od_ms=round(od_ms,1), bpm=mapa["bpm"]*vel)

ESPEJOS = ("https://catboy.best/d/{}", "https://api.nerinyan.moe/d/{}", "https://osu.direct/api/d/{}")

def asegurar_mapa(cfg, b, md5):
    """Si no tienes esta versión del mapa, la baja a la carpeta Songs; danser la descomprime solo."""
    base = Path(cfg["danser_dir"])
    perfil = base / "settings" / f"{cfg.get('perfil_danser') or 'default'}.json"
    ruta = ""
    if perfil.exists():
        ruta = json.loads(perfil.read_text(encoding="utf-8-sig")).get("General", {}).get("OsuSongsDir", "")
    songs = base / (ruta or Path(os.environ.get("LOCALAPPDATA", "")) / "osu!" / "Songs")
    if not songs.is_dir():
        raise SystemExit(f"No existe la carpeta Songs que usa danser: {songs}\nCorrígela en los ajustes de danser.")
    conjunto = b["beatmapset_id"]
    for carpeta in songs.glob(f"{conjunto} *"):
        for archivo in carpeta.glob("*.osu"):
            if hashlib.md5(archivo.read_bytes()).hexdigest() == md5: return
    bs = b["beatmapset"]
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", f"{conjunto} {bs['artist']} - {bs['title']}")[:120].rstrip(". ")
    for espejo in ESPEJOS:
        url = espejo.format(conjunto)
        print(f"No tienes el mapa. Descargando de {url.split('/')[2]}...")
        try:
            r = requests.get(url, timeout=180, headers={"User-Agent": "cpol-intro/1.0"})
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                if not any(n.endswith(".osu") and hashlib.md5(z.read(n)).hexdigest() == md5 for n in z.namelist()):
                    print("  Esa copia no coincide con la versión del replay."); continue
        except (requests.RequestException, zipfile.BadZipFile) as e:
            print(f"  Falló: {e}"); continue
        (songs / f"{nombre} (auto).osz").write_bytes(r.content)
        print("  Mapa descargado.")
        return
    raise SystemExit("No pude descargar el mapa. Bájalo desde osu! y vuelve a intentar.")

def datos(replay, cfg):
    md5, nombre, mods, play = leer_replay(replay)
    s = requests.Session()
    r = s.post("https://osu.ppy.sh/oauth/token", timeout=30, data={
        "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
        "grant_type": "client_credentials", "scope": "public"})
    if not r.ok: raise SystemExit("La API rechazó la clave. Revisa config.json.")
    s.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    def pedir(metodo, url, **kw):
        r = s.request(metodo, API + url, timeout=30, **kw)
        if not r.ok: raise SystemExit(f"Error {r.status_code} de la API en {url}")
        return r.json()
    r = s.get(f"{API}/users/{requests.utils.quote(nombre)}/osu", params={"key": "username"}, timeout=30)
    if r.status_code == 404:  # restringido o con nombre cambiado: se sigue solo con lo del replay
        print(f"No hay perfil público de {nombre}; la intro saldrá sin sus estadísticas.")
        letra = base64.b64encode(f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128"><rect width="128" height="128" fill="#555b66"/><text x="64" y="90" font-size="72" font-family="Arial" fill="#fff" text-anchor="middle">?</text></svg>'.encode()).decode()
        u = {"username": nombre, "avatar_url": "data:image/svg+xml;base64," + letra, "country_code": "", "statistics": {}}
    elif r.ok: u = r.json()
    else: raise SystemExit(f"Error {r.status_code} de la API al buscar el usuario")
    b = pedir("GET", "/beatmaps/lookup", params={"checksum": md5})
    asegurar_mapa(cfg, b, md5)
    bs, st = b["beatmapset"], u["statistics"]
    estrellas = pedir("POST", f"/beatmaps/{b['id']}/attributes",
                      json={"mods": mods & (2|16|64|256|1024), "ruleset": "osu"})["attributes"]["star_rating"]
    meses = u.get("monthly_playcounts") or []
    etiquetas, visto = [], None
    for i, m in enumerate(meses):
        anio = m["start_date"][:4]
        if anio != visto and int(anio) % 2 == 0: etiquetas.append([i, anio])
        visto = anio
    mapa_osu = requests.get(f"https://osu.ppy.sh/osu/{b['id']}", timeout=30)
    if not mapa_osu.ok or not mapa_osu.content: raise SystemExit("No pude descargar el archivo del mapa.")
    badges = u.get("badges") or []
    top = []
    mejores = pedir("GET", f"/users/{u['id']}/scores/best", params={"mode": "osu", "limit": 100}) if "id" in u else []
    for x in mejores:
        fecha = x.get("ended_at") or x.get("created_at")
        top.append(dict(mapa_id=x["beatmap"]["id"], titulo=x["beatmapset"]["title"], mini=x["beatmapset"]["covers"]["list@2x"],
            pp=x.get("pp") or 0, grado=grado(x["rank"]), hace=hace(datetime.fromisoformat(fecha.replace("Z", "+00:00"))),
            mods=[m if isinstance(m, str) else m["acronym"] for m in x["mods"] if m != "CL" and not (isinstance(m, dict) and m["acronym"] == "CL")]))
    return {
        "play": play, "top": top,
        "jugador": dict(sin_perfil="id" not in u, nombre=u["username"], avatar=u["avatar_url"], cover=u.get("cover_url"),
            pais=u["country_code"], rank=st.get("global_rank"), rank_pais=st.get("country_rank"),
            pp=st.get("pp"), partidas=st.get("play_count"), horas=(st.get("play_time") or 0)/3600,
            historial=[m["count"] for m in meses], etiquetas=etiquetas,
            n_badges=len(badges), badges=[x["image_url"] for x in badges[:4]]),
        "mapa": dict(ajustar(b, mods), id=b["id"], max_combo=b.get("max_combo"),
            fondo=f"https://assets.ppy.sh/beatmaps/{bs['id']}/covers/fullsize.jpg", titulo=bs["title"], artista=bs["artist"], dificultad=b["version"],
            cover=bs["covers"]["cover@2x"], miniatura=bs["covers"]["list@2x"],
            mapper=bs["creator"], mapper_avatar=f"https://a.ppy.sh/{bs['user_id']}",
            favs=bs["favourite_count"], plays=bs["play_count"], estrellas=estrellas,
            osu=mapa_osu.content.decode("utf-8-sig", "replace"), mods_bits=mods & (2|16|64|256|1024),
            mods="".join(n for v, n in MODS if mods & v and not (n == "DT" and mods & 512))),
    }

def buscar_danser(cfg):
    """Usa danser_dir si sirve; si no, busca danser-cli.exe junto al script."""
    indicado = str(cfg.get("danser_dir") or "").strip()
    if indicado and (AQUI / indicado / "danser-cli.exe").exists(): return str((AQUI / indicado).resolve())
    for c in (AQUI / "danser", AQUI, AQUI.parent / "danser"):
        if (c / "danser-cli.exe").exists(): return str(c.resolve())
    for c in AQUI.rglob("danser-cli.exe"): return str(c.parent.resolve())
    raise SystemExit(f"No encuentro danser. Copia su carpeta dentro de {AQUI}")

def programa(cfg, nombre):
    base = Path(cfg["danser_dir"])
    for c in (base / f"{nombre}.exe", base / "ffmpeg" / f"{nombre}.exe", base / "ffmpeg" / "bin" / f"{nombre}.exe"):
        if c.exists(): return str(c)
    encontrado = shutil.which(nombre)
    if not encontrado: raise SystemExit(f"No encuentro {nombre}. Revisa danser_dir en config.json.")
    return encontrado

def rosu():
    """Calculadora de dificultad rosu-pp; se descarga solo la primera vez."""
    carpeta = CACHE_ROSU
    js, wasm = carpeta / "rosu_pp_js.js", carpeta / "rosu_pp_js_bg.wasm"
    if not (js.exists() and wasm.exists()):
        r = requests.get("https://registry.npmjs.org/rosu-pp-js/-/rosu-pp-js-4.0.1.tgz", timeout=60)
        r.raise_for_status()
        carpeta.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(r.content)) as t:
            for destino in (js, wasm):
                destino.write_bytes(t.extractfile("package/" + destino.name).read())
    return js.read_text(encoding="utf-8"), base64.b64encode(wasm.read_bytes()).decode()

CALCULO = """([js, wasm, osu, mods]) => {
  const bytes = Uint8Array.from(atob(wasm), c => c.charCodeAt(0));
  const pedir = n => n === 'util' ? {TextDecoder, TextEncoder, inspect: {custom: Symbol()}}
    : n === 'fs' ? {readFileSync: () => bytes} : {join: () => ''};
  const module = {exports: {}};
  new Function('module', 'exports', 'require', '__dirname', js)(module, module.exports, pedir, '');
  const mapa = new module.exports.Beatmap(osu);
  const s = new module.exports.Difficulty({mods}).strains(mapa);
  return {aim: Array.from(s.aim), speed: Array.from(s.speed), paso: s.sectionLength};
}"""

def ejecutar(orden, base):
    """Corre danser mostrando su salida y la devuelve como texto."""
    p = subprocess.Popen(orden, cwd=base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    lineas = []
    for linea in p.stdout:
        print(linea, end=""); lineas.append(linea)
    if p.wait(): raise RuntimeError("danser terminó con error")
    return "".join(lineas)

def estrellas_danser(log):
    bloque = re.search(r"Stars:(.*?)SS PP:(.*?Total:\s+[\d.]+)", log, re.S)
    if not bloque: return {}
    s = {k.lower(): float(v) for k, v in re.findall(r"(Aim|Speed|Reading|Total):\s+([\d.]+)", bloque[1])}
    s["pp"] = float(re.search(r"Total:\s+([\d.]+)", bloque[2])[1])
    return s

def curva_danser(replay, cfg, mapa):
    """Captura la gráfica de dificultad de danser (blanco sobre negro) y la mide columna a columna."""
    base = Path(cfg["danser_dir"])
    tiempos = [int(float(l.split(",")[2])) for l in mapa["osu"].split("[HitObjects]")[1].split()
               if l.count(",") >= 4]
    ajustes = json.loads((base / "settings" / f"{cfg.get('perfil_danser') or 'default'}.json").read_text(encoding="utf-8-sig"))
    hud, campo = ajustes["Gameplay"], ajustes["Playfield"]
    for v in hud.values():
        if isinstance(v, dict):
            for clave in ("Show", "Enabled"):
                if clave in v: v[clave] = False
    hud.update(Statistics=[], ShowWarningArrows=False)
    blanco = {"Hue": 0, "Saturation": 0, "Value": 1}
    hud["StrainGraph"].update(Show=True, Opacity=1, XPosition=0, YPosition=0, Align="TopLeft",
                              Width=600, Height=200, BgColor=blanco, FgColor=blanco)
    hud["StrainGraph"]["Outline"]["Show"] = False
    campo["Background"]["Dim"] = {"Intro": 1, "Normal": 1, "Breaks": 1}
    campo["Background"]["Triangles"]["Enabled"] = False
    campo["SeizureWarning"]["Enabled"] = False
    perfil, nombre = base / "settings" / "cpol_grafica.json", f"cpol_graf_{int(time.time())}"
    perfil.write_text(json.dumps(ajustes), encoding="utf-8")
    try:
        ejecutar([programa(cfg, "danser-cli"), f"-replay={replay}", "-settings=cpol_grafica",
                  f"-ss={max(0.5, tiempos[0]/1000 - 1.5):.2f}", f"-out={nombre}"], base)
    finally:
        perfil.unlink(missing_ok=True)
    foto = base / "screenshots" / f"{nombre}.png"
    with open(foto, "rb") as f:  # el alto está en la cabecera PNG; el ffprobe de danser no lee PNG
        alto = struct.unpack(">II", f.read(24)[16:])[1]
    escala = alto / 768
    w, h = round(600 * escala), round(200 * escala)
    import imageio_ffmpeg
    px = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(foto),
        "-vf", f"crop={w}:{h}:0:0,format=gray", "-f", "rawvideo", "-"])
    foto.unlink(missing_ok=True)
    umbral = max(40, max(px) * 0.5)
    v = [sum(px[y*w + x] > umbral for y in range(h)) / h for x in range(w)]
    if max(v) < 0.15 or min(v) > 0.9: raise RuntimeError("la captura no muestra la gráfica")
    vel = 1.5 if mapa["mods_bits"] & 64 else 0.75 if mapa["mods_bits"] & 256 else 1
    return {"total": v, "inicio": tiempos[0] / vel, "fin": tiempos[-1] / vel}

def abrir(p, ancho, pagina="intro.html"):
    nav = p.chromium.launch()
    pag = nav.new_page(viewport={"width": 1456, "height": 819}, device_scale_factor=ancho/1456)
    pag.goto((PLANTILLAS / pagina).as_uri())
    if pagina != "intro.html":  # mismos colores que la intro
        intro = (PLANTILLAS / "intro.html").read_text(encoding="utf-8")
        pag.add_script_tag(content=re.search(r"// Toma el tono.*?(?=\nlet ritmo)", intro, re.S)[0])
    return nav, pag

def tanda(info, carpeta, ancho, primero, paso, pagina, duracion):
    """Dibuja los cuadros primero, primero+paso, primero+2*paso... en su propio navegador."""
    with sync_playwright() as p:
        nav, pag = abrir(p, ancho, pagina)
        pag.evaluate("d => init(d)", info)
        # captura directa con compresión rápida: misma imagen, mucho menos tiempo
        cdp = pag.context.new_cdp_session(pag)
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1456, "height": 819, "deviceScaleFactor": ancho/1456, "mobile": False})
        cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        for i in range(primero, round(duracion * FPS), paso):
            pag.evaluate("t => render(t)", i / FPS)
            foto = cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True,
                "clip": {"x": 0, "y": 0, "width": 1456, "height": 819, "scale": 1}, "captureBeyondViewport": False})
            (carpeta / f"{i:04d}.png").write_bytes(base64.b64decode(foto["data"]))
        nav.close()

def cuadros(info, carpeta, ancho):
    mapa = info["mapa"]
    if str(mapa.get("cover")).startswith("http"):  # copia local para leer sus colores
        r = requests.get(mapa["cover"], timeout=30)
        if r.ok: mapa["muestra"] = "data:image/jpeg;base64," + base64.b64encode(r.content).decode()
    osu = mapa.pop("osu", None)
    if not mapa.get("fuerzas"):  # respaldo si falla la captura de danser
        with sync_playwright() as p:
            nav, pag = abrir(p, ancho)
            mapa["fuerzas"] = pag.evaluate(CALCULO, [*rosu(), osu, mapa["mods_bits"]])
            nav.close()
    dibujar(info, carpeta, ancho, "intro.html", DURACION)

def dibujar(info, carpeta, ancho, pagina, duracion):
    n, total, inicio = max(1, min(4, os.cpu_count() or 1)), round(duracion * FPS), time.time()
    with ProcessPoolExecutor(n) as grupo:
        trabajos = [grupo.submit(tanda, info, carpeta, ancho, k, n, pagina, duracion) for k in range(n)]
        while not all(t.done() for t in trabajos):
            print(f"\r  cuadro {len(list(carpeta.glob('*.png')))}/{total}", end="", flush=True)
            time.sleep(1)
        for t in trabajos: t.result()
    print(f"\r  {total} cuadros en {time.time() - inicio:.0f} s")

_CODIF_CACHE = {}

def _args_codificador(enc, perfil):
    args = ["-c:v", enc]
    if enc == "h264_nvenc":
        args += ["-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0"]
    elif enc == "h264_amf":
        args += ["-rc", "cqp", "-qp_i", "19", "-qp_p", "19", "-quality", "quality"]
    elif enc == "h264_qsv":
        args += ["-global_quality", "19", "-preset", "medium"]
    elif enc == "libx264":
        args += ["-crf", "18", "-preset", "veryfast", "-x264-params", "repeat-headers=1:open-gop=0:bframes=0"]
    elif enc == "hevc_nvenc":
        args += ["-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0"]
    elif enc == "hevc_amf":
        args += ["-rc", "cqp", "-qp_i", "20", "-qp_p", "20", "-quality", "quality"]
    elif enc == "hevc_qsv":
        args += ["-global_quality", "20", "-preset", "medium"]
    elif enc == "libx265":
        args += ["-crf", "19", "-preset", "fast", "-x265-params", "log-level=error:repeat-headers=1:no-open-gop=1:bframes=0"]
    if perfil and perfil.lower() in ("main", "high", "baseline"):
        args += ["-profile:v", perfil.lower()]
    return args

def elegir_codificador(ffmpeg, codec, perfil=None, modo="auto"):
    """Elige el mejor codificador disponible (NVIDIA/AMD/Intel) con respaldo universal a CPU."""
    clave = (ffmpeg, codec, perfil, modo)
    if clave in _CODIF_CACHE:
        return list(_CODIF_CACHE[clave])
    gpu = {"h264": ("h264_nvenc", "h264_amf", "h264_qsv"),
           "hevc": ("hevc_nvenc", "hevc_amf", "hevc_qsv")}.get(codec, ())
    cpu = ("libx265",) if codec == "hevc" else ("libx264",)
    candidatos = cpu if modo == "cpu" else gpu + cpu
    for enc in candidatos:
        args = _args_codificador(enc, perfil)
        prueba = subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi",
            "-i", "color=c=black:s=256x256:r=60:d=0.05",
            *args, "-pix_fmt", "yuv420p", "-f", "null", "-"],
            capture_output=True, text=True)
        if prueba.returncode == 0:
            print(f"  Codificador ({codec}): {enc}")
            _CODIF_CACHE[clave] = args
            return list(args)
    respaldo = _args_codificador("libx264", None)
    _CODIF_CACHE[clave] = respaldo
    return list(respaldo)

def leer_keyframes(ffprobe, video):
    """Lee solo cabeceras de paquetes (muy rápido) para encontrar los keyframes exactos."""
    salida = subprocess.check_output([ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(video)], text=True)
    kfs = []
    for linea in salida.splitlines():
        partes = linea.split(",")
        if len(partes) >= 2 and partes[1].startswith("K") and "D" not in partes[1]:
            try: kfs.append(float(partes[0]))
            except ValueError: pass
    return sorted(set(kfs))

def _args_formato(v):
    """Iguala color, FPS, escala de tiempo y etiqueta para que -c copy pegue sin cortes."""
    args = ["-pix_fmt", "yuv420p"]
    for campo, flag in (("color_range", "-color_range"), ("color_space", "-colorspace"),
                        ("color_primaries", "-color_primaries"), ("color_transfer", "-color_trc")):
        val = v.get(campo)
        if val and val != "unknown":
            args += [flag, val]
    if v.get("r_frame_rate") and v["r_frame_rate"] != "0/0":
        args += ["-r", v["r_frame_rate"]]
    tb = v.get("time_base", "")
    if "/" in tb:
        num_tb, den_tb = tb.split("/", 1)
        if num_tb == "1" and den_tb.isdigit():
            args += ["-video_track_timescale", den_tb]
    tag = v.get("codec_tag_string")
    if tag and tag not in ("[0][0][0][0]", "unknown"):
        args += ["-tag:v", tag]
    return args

def _unir_por_segmentos(ffmpeg, ffprobe, video, v, largo, ancho, alto, hay_audio, intro_dir, outro_dir, salida, cfg, tmp):
    """Recodifica solo intro y outro (en keyframes) y copia el centro intacto (-c copy)."""
    codec = v.get("codec_name")
    if codec not in ("h264", "hevc") or v.get("pix_fmt") != "yuv420p":
        return False
    congelar = bool(cfg.get("congelar_inicio"))
    kfs = leer_keyframes(ffprobe, video)
    t_intro = next((t for t in kfs if t >= DURACION + 0.05), None)
    t_outro = next((t for t in reversed(kfs) if t <= largo - OUTRO - 0.05), None) if outro_dir else None
    fin_medio = t_outro if t_outro is not None else largo
    if t_intro is None or (outro_dir and t_outro is None) or (fin_medio - t_intro) < 4.0:
        return False

    modo = str(cfg.get("codificador") or "auto").lower()
    enc = elegir_codificador(ffmpeg, codec, v.get("profile"), modo)
    fmt = _args_formato(v)
    tag = v.get("codec_tag_string")
    tag_copy = ["-tag:v", tag] if tag and tag not in ("[0][0][0][0]", "unknown") else []
    tb = v.get("time_base", "")
    ts_copy = ["-video_track_timescale", tb.split("/", 1)[1]] if tb.startswith("1/") and tb[2:].isdigit() else []

    s1, s2, s3 = tmp / "seg_intro.mp4", tmp / "seg_mid.mp4", tmp / "seg_outro.mp4"
    # 1) Intro (0 .. t_intro)
    base1 = f"[0:v]tpad=start_duration={DURACION}:start_mode=clone[b]" if congelar else "[0:v]null[b]"
    filtro1 = f"{base1};[1:v]scale={ancho}:{alto}[i];[b][i]overlay=eof_action=pass,format=yuv420p[v]"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-t", f"{t_intro:.6f}", "-i", str(video),
        "-framerate", str(FPS), "-i", str(intro_dir / "%04d.png"),
        "-filter_complex", filtro1, "-map", "[v]", *enc, *fmt, "-an", str(s1)], check=True)

    # 2) Centro intacto (t_intro .. fin_medio)
    cmd_mid = [ffmpeg, "-y", "-v", "error", "-ss", f"{t_intro:.6f}"]
    if t_outro is not None:
        cmd_mid += ["-to", f"{t_outro:.6f}"]
    cmd_mid += ["-i", str(video), "-c:v", "copy", "-an", *tag_copy, *ts_copy, str(s2)]
    subprocess.run(cmd_mid, check=True)

    partes = [s1, s2]
    # 3) Outro (t_outro .. fin)
    if outro_dir:
        desde_rel = (largo - OUTRO) - t_outro
        filtro3 = f"[1:v]scale={ancho}:{alto},setpts=PTS+{desde_rel:.3f}/TB[o];[0:v][o]overlay,format=yuv420p[v]"
        subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{t_outro:.6f}", "-i", str(video),
            "-framerate", str(FPS), "-i", str(outro_dir / "%04d.png"),
            "-filter_complex", filtro3, "-map", "[v]", *enc, *fmt, "-an", str(s3)], check=True)
        partes.append(s3)

    lista = tmp / "concat.txt"
    lista.write_text("\n".join(f"file '{p.as_posix()}'" for p in partes), encoding="utf-8")
    audio = ["-map", "1:a?", "-c:a", "copy"]
    if congelar and hay_audio:
        audio = ["-map", "1:a", "-af", f"adelay={int(DURACION*1000)}:all=1", "-c:a", "aac", "-b:a", "256k"]
    subprocess.run([ffmpeg, "-y", "-v", "error", "-stats", "-f", "concat", "-safe", "0", "-i", str(lista),
        "-i", str(video), "-map", "0:v:0", *audio, "-c:v", "copy", "-movflags", "+faststart", str(salida)], check=True)

    esperado = largo + (DURACION if congelar else 0)
    real = float(subprocess.check_output([ffprobe, "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(salida)], text=True).strip())
    if abs(real - esperado) > 0.25:
        raise RuntimeError(f"duración inesperada ({real:.2f}s vs {esperado:.2f}s)")
    # Verifica que ambos empalmes decodifiquen limpio (evita corrupción si difieren cabeceras SPS/PPS)
    cortes = [t_intro + (DURACION if congelar else 0)]
    if t_outro is not None:
        cortes.append(t_outro + (DURACION if congelar else 0))
    for corte in cortes:
        chk = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{max(0, corte - 0.5):.2f}",
            "-t", "1.2", "-i", str(salida), "-f", "null", "-"], capture_output=True, text=True)
        if chk.returncode != 0 or chk.stderr.strip():
            raise RuntimeError(f"empalme inválido cerca de {corte:.1f}s")
    return True

def poner_intro(video, info, salida, cfg):
    import imageio_ffmpeg  # ffmpeg completo, no el de danser
    ffmpeg, ffprobe = imageio_ffmpeg.get_ffmpeg_exe(), programa(cfg, "ffprobe")
    meta = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]))
    largo, meta = float(meta["format"]["duration"]), meta["streams"]
    v = next(x for x in meta if x["codec_type"] == "video")
    ancho, alto = v["width"], v["height"]
    hay_audio = any(x["codec_type"] == "audio" for x in meta)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        print("Dibujando la intro...")
        cuadros(info, tmp_path, ancho)
        fin = None
        if info.get("final"):
            print("Dibujando la outro...")
            fin = tmp_path / "outro"; fin.mkdir()
            dibujar(info, fin, ancho, "outro.html", OUTRO)
        print("Uniendo al video...")
        t_union = time.time()
        try:
            if _unir_por_segmentos(ffmpeg, ffprobe, video, v, largo, ancho, alto, hay_audio, tmp_path, fin, salida, cfg, tmp_path):
                print(f"  Unido en {time.time() - t_union:.1f} s (centro copiado sin recodificar)")
                return
        except Exception as e:
            print(f"  AVISO: unión rápida no disponible ({e}). Recodificando video completo...")
        base, audio = "[0:v]null[b]", ["-map", "0:a?", "-c:a", "copy"]
        if cfg.get("congelar_inicio"):
            base = f"[0:v]tpad=start_duration={DURACION}:start_mode=clone[b]"
            if hay_audio:
                audio = ["-map", "0:a", "-af", f"adelay={int(DURACION*1000)}:all=1", "-c:a", "aac", "-b:a", "256k"]
        filtro = f"{base};[1:v]scale={ancho}:{alto}[i];[b][i]overlay=eof_action=pass"
        entradas = ["-framerate", str(FPS), "-i", str(tmp_path / "%04d.png")]
        if fin:
            desde = largo + (DURACION if cfg.get("congelar_inicio") else 0) - OUTRO
            entradas += ["-framerate", str(FPS), "-i", str(fin / "%04d.png")]
            filtro += f"[x];[2:v]scale={ancho}:{alto},setpts=PTS+{desde:.3f}/TB[o];[x][o]overlay"
        filtro += ",format=yuv420p[v]"
        modo = str(cfg.get("codificador") or "auto").lower()
        enc = elegir_codificador(ffmpeg, "h264", None, modo)
        subprocess.run([ffmpeg, "-y", "-v", "error", "-stats", "-i", str(video),
            *entradas,
            "-filter_complex", filtro, "-map", "[v]", *audio,
            *enc, "-movflags", "+faststart", str(salida)], check=True)
        print(f"  Unido en {time.time() - t_union:.1f} s")

def ruta_salida(mapa):
    """videos/Artista - Título [Dificultad].mp4, sin sobrescribir los anteriores."""
    nombre = f"{mapa['artista']} - {mapa['titulo']} [{mapa['dificultad']}]"
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre)[:150].rstrip(". ")
    carpeta = AQUI / "videos"
    carpeta.mkdir(exist_ok=True)
    salida, n = carpeta / f"{nombre}.mp4", 2
    while salida.exists():
        salida, n = carpeta / f"{nombre} ({n}).mp4", n + 1
    return salida

def procesar(replay, cfg):
    replay = Path(replay).resolve()
    print(f"\n== {replay.name}\nBuscando datos en osu!...")
    info = datos(replay, cfg)
    base = Path(cfg["danser_dir"])
    nombre = f"cpol_{int(time.time())}"
    orden = [programa(cfg, "danser-cli"), f"-replay={replay}", f"-out={nombre}"]
    perfil, con_outro = cfg.get("perfil_danser"), cfg.get("outro", True)
    temporal = base / "settings" / "cpol_render.json"
    if con_outro:
        ajustes = json.loads((base / "settings" / f"{perfil or 'default'}.json").read_text(encoding="utf-8-sig"))
        ajustes["Gameplay"].update(ShowResultsScreen=True, ResultsScreenTime=OUTRO - 1)
        temporal.write_text(json.dumps(ajustes), encoding="utf-8")
        perfil = "cpol_render"
    if perfil: orden.append(f"-settings={perfil}")
    try:
        log = ejecutar(orden, base)
    finally:
        temporal.unlink(missing_ok=True)
    s = estrellas_danser(log)
    if s:
        info["mapa"].update(estrellas=s["total"], danser=s)
    carpeta = Path(cfg.get("carpeta_videos") or base / "videos")
    hechos = list(carpeta.glob(nombre + ".*"))
    if not hechos: raise SystemExit(f"danser no dejó ningún video en {carpeta}")
    salida = ruta_salida(info["mapa"])
    try:
        info["mapa"]["fuerzas"] = curva_danser(replay, cfg, info["mapa"])
    except Exception as e:
        print(f"AVISO: no pude usar la gráfica de danser ({e}). Uso rosu-pp.")
    if con_outro: info["final"] = final_de_la_play(info, log)
    poner_intro(hechos[0], info, salida, cfg)
    for h in hechos:
        h.unlink(missing_ok=True)
    print("Listo:", salida)

if __name__ == "__main__":
    if len(sys.argv) < 2: raise SystemExit("Arrastra uno o varios .osr sobre render.bat")
    ruta_cfg = AQUI / "config.json"
    if not ruta_cfg.is_file(): raise SystemExit("Falta config.json. Copia config.example.json y rellena client_id y client_secret.")
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8-sig"))
    cfg["danser_dir"] = buscar_danser(cfg)
    print("danser:", cfg["danser_dir"])
    for r in sys.argv[1:]:
        procesar(r, cfg)
