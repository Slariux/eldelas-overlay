"""Integración con danser: autodetección, render, estrellas/PP y curva de dificultad."""
import ctypes
import json
import re
import shutil
import struct
import subprocess
import time
from ctypes import wintypes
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
        if f.get("pp") is None:
            f["pp"] = 0
        f["grado"] = (
            "SS" if f["acc"] == 100 else
            "S" if f["acc"] >= 95 and not f["miss"] else
            "A" if f["acc"] >= 90 else
            "B" if f["acc"] >= 80 else "C"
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


def _pp_de_tabla(log):
    filas = ([c.strip() for c in re.split(r"[\u2502\u2503|]", l)][1:-1] for l in log.splitlines())
    fila = next((c for c in filas if len(c) == 13 and c[0].isdigit()), None)
    if not fila:
        return None
    try:
        return float(fila[12])
    except (TypeError, ValueError):
        return None


def pp_replay_oculto(replay, cfg):
    """Reproduce el replay en un escritorio oculto, sin video, y lee el PP de danser."""
    from . import control

    if not hasattr(ctypes, "windll"):
        raise RuntimeError("el cálculo oculto de pp solo está en Windows")
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    nombre_escritorio = f"eldelas_pp_{int(time.time() * 1000)}"
    escritorio = user32.CreateDesktopW(nombre_escritorio, None, None, 0, 0x10000000, None)
    if not escritorio:
        raise RuntimeError("no pude crear un escritorio oculto para danser")

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    class STARTUPINFO(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
            ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
        ]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
        ]

    sa = SECURITY_ATTRIBUTES()
    sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    sa.bInheritHandle = True
    lectura = wintypes.HANDLE()
    escritura = wintypes.HANDLE()
    if not kernel32.CreatePipe(ctypes.byref(lectura), ctypes.byref(escritura), ctypes.byref(sa), 0):
        user32.CloseDesktop(escritorio)
        raise RuntimeError("no pude abrir la salida oculta de danser")
    kernel32.SetHandleInformation(lectura, 1, 0)

    base = Path(cfg["danser_dir"])
    exe = buscar_programa(cfg, "danser-cli")
    orden = f"\"{exe}\" -replay=\"{replay}\" -skip -nodbcheck -noupdatecheck"
    inicio = STARTUPINFO()
    inicio.cb = ctypes.sizeof(STARTUPINFO)
    inicio.lpDesktop = nombre_escritorio
    inicio.dwFlags = 0x00000100 | 0x00000001
    inicio.wShowWindow = 0
    inicio.hStdOutput = escritura
    inicio.hStdError = escritura
    proceso = PROCESS_INFORMATION()
    creado = kernel32.CreateProcessW(
        None, ctypes.c_wchar_p(orden), None, None, True, control.SIN_VENTANA,
        None, str(base), ctypes.byref(inicio), ctypes.byref(proceso),
    )
    kernel32.CloseHandle(escritura)
    if not creado:
        kernel32.CloseHandle(lectura)
        user32.CloseDesktop(escritorio)
        raise RuntimeError("no pude arrancar danser oculto")

    vigilado = _ProcesoOculto(proceso.hProcess, proceso.dwProcessId)
    control.registrar(vigilado)
    trozos = []
    buf = ctypes.create_string_buffer(4096)
    leidos = wintypes.DWORD()
    disponibles = wintypes.DWORD()
    pp = None
    limite = time.time() + 180
    try:
        while True:
            control.comprobar()
            if _ventana_danser_visible(proceso.dwProcessId):
                raise RuntimeError("danser abrió una ventana visible")
            kernel32.PeekNamedPipe(lectura, None, 0, None, ctypes.byref(disponibles), None)
            if disponibles.value:
                kernel32.ReadFile(lectura, buf, 4096, ctypes.byref(leidos), None)
                trozos.append(buf.raw[:leidos.value])
                pp = _pp_de_tabla(b"".join(trozos).decode("utf-8", "replace"))
                if pp is not None:
                    break
            elif kernel32.WaitForSingleObject(proceso.hProcess, 50) != 258:
                while True:
                    kernel32.PeekNamedPipe(lectura, None, 0, None, ctypes.byref(disponibles), None)
                    if not disponibles.value:
                        break
                    kernel32.ReadFile(lectura, buf, 4096, ctypes.byref(leidos), None)
                    trozos.append(buf.raw[:leidos.value])
                pp = _pp_de_tabla(b"".join(trozos).decode("utf-8", "replace"))
                break
            if time.time() > limite:
                raise RuntimeError("danser no devolvió el pp a tiempo")
    finally:
        kernel32.TerminateProcess(proceso.hProcess, 1)
        kernel32.WaitForSingleObject(proceso.hProcess, 5000)
        control.olvidar(vigilado)
        kernel32.CloseHandle(lectura)
        kernel32.CloseHandle(proceso.hProcess)
        kernel32.CloseHandle(proceso.hThread)
        user32.CloseDesktop(escritorio)
    if pp is None:
        raise RuntimeError("danser no dejó el pp del replay")
    return pp


class _ProcesoOculto:
    """Adaptador mínimo para que cancelar pueda matar danser oculto."""

    def __init__(self, handle, pid):
        self._handle = handle
        self.pid = pid

    def poll(self):
        codigo = wintypes.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(self._handle, ctypes.byref(codigo))
        return None if codigo.value == 259 else codigo.value

    def terminate(self):
        ctypes.windll.kernel32.TerminateProcess(self._handle, 1)

    def kill(self):
        self.terminate()


def _ventana_danser_visible(pid):
    user32 = ctypes.windll.user32
    visto = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def _mirar(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        otro = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(otro))
        if otro.value == pid:
            visto.append(hwnd)
        return True

    user32.EnumWindows(_mirar, 0)
    return bool(visto)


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
