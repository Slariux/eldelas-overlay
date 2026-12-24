"""Codificación adaptativa (GPU NVIDIA/AMD/Intel o CPU) y unión rápida por segmentos."""
import json
import subprocess
import tempfile
import time
from pathlib import Path

from . import control
from .danser import buscar_programa
from .overlay import DURACION, FPS, OUTRO, generar_intro, nombre_plantilla, renderizar_cuadros

# danser adelanta la pantalla de resultados respecto a largo-OUTRO.
# La outro empieza un poco antes y su fondo es opaco desde el primer cuadro.
ANTICIPO_OUTRO = 0.20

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
    gpu = {
        "h264": ("h264_nvenc", "h264_amf", "h264_qsv"),
        "hevc": ("hevc_nvenc", "hevc_amf", "hevc_qsv"),
    }.get(codec, ())
    cpu = ("libx265",) if codec == "hevc" else ("libx264",)
    candidatos = cpu if modo == "cpu" else gpu + cpu
    for enc in candidatos:
        args = _args_codificador(enc, perfil)
        try:
            control.correr(
                [
                    ffmpeg, "-v", "error", "-f", "lavfi",
                    "-i", "color=c=black:s=256x256:r=60:d=0.05",
                    *args, "-pix_fmt", "yuv420p", "-f", "null", "-",
                ],
                check=True,
            )
            prueba_ok = True
        except subprocess.CalledProcessError:
            prueba_ok = False
        except control.Cancelado:
            raise
        if prueba_ok:
            print(f"  Codificador ({codec}): {enc}")
            _CODIF_CACHE[clave] = args
            return list(args)
    respaldo = _args_codificador("libx264", None)
    _CODIF_CACHE[clave] = respaldo
    return list(respaldo)


def leer_keyframes(ffprobe, video):
    """Lee solo cabeceras de paquetes para obtener los keyframes exactos."""
    salida = control.correr(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(video),
        ],
        capturar=True,
    )
    kfs = []
    for linea in salida.splitlines():
        partes = linea.split(",")
        if len(partes) >= 2 and partes[1].startswith("K") and "D" not in partes[1]:
            try:
                kfs.append(float(partes[0]))
            except ValueError:
                pass
    return sorted(set(kfs))


def _args_formato(v):
    """Iguala color, FPS, escala de tiempo y etiqueta para empalmar con -c copy."""
    args = ["-pix_fmt", "yuv420p"]
    for campo, flag in (
        ("color_range", "-color_range"),
        ("color_space", "-colorspace"),
        ("color_primaries", "-color_primaries"),
        ("color_transfer", "-color_trc"),
    ):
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


def _args_audio(hay_audio, congelar=False):
    """Audio AAC para Twitter y Discord móvil. Si no hay pista, el MP4 sale sin audio."""
    if not hay_audio:
        return ["-an"]
    args = ["-map", "1:a:0"]
    if congelar:
        args += ["-af", f"adelay={int(DURACION * 1000)}:all=1"]
    return args + ["-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000"]


def _unir_por_segmentos(ffmpeg, ffprobe, video, v, largo, ancho, alto, hay_audio, intro_dir, outro_dir, salida, cfg, tmp):
    """Recodifica solo intro y outro (en keyframes) y copia el centro intacto (-c copy)."""
    codec = v.get("codec_name")
    # El centro se copia tal cual: solo sirve si danser ya entregó H.264.
    # HEVC u otro codec se recodifica entero a H.264 en el camino de respaldo.
    if codec != "h264" or v.get("pix_fmt") != "yuv420p":
        return False
    congelar = bool(cfg.get("congelar_inicio"))
    kfs = leer_keyframes(ffprobe, video)
    t_intro = next((t for t in kfs if t >= DURACION + 0.05), None)
    inicio_outro = max(0.0, largo - OUTRO - ANTICIPO_OUTRO)
    t_outro = next((t for t in reversed(kfs) if t <= inicio_outro), None) if outro_dir else None
    fin_medio = t_outro if t_outro is not None else largo
    if t_intro is None or (outro_dir and t_outro is None) or (fin_medio - t_intro) < 4.0:
        return False

    modo = str(cfg.get("codificador") or "auto").lower()
    enc = elegir_codificador(ffmpeg, "h264", None, modo)
    fmt = _args_formato(v)
    tag = v.get("codec_tag_string")
    tag_copy = ["-tag:v", tag] if tag and tag not in ("[0][0][0][0]", "unknown") else []
    tb = v.get("time_base", "")
    ts_copy = ["-video_track_timescale", tb.split("/", 1)[1]] if tb.startswith("1/") and tb[2:].isdigit() else []

    s1, s2, s3 = tmp / "seg_intro.mp4", tmp / "seg_mid.mp4", tmp / "seg_outro.mp4"
    # 1) Intro (0 .. t_intro)
    base1 = f"[0:v]tpad=start_duration={DURACION}:start_mode=clone[b]" if congelar else "[0:v]null[b]"
    filtro1 = f"{base1};[1:v]scale={ancho}:{alto}[i];[b][i]overlay=eof_action=pass,format=yuv420p[v]"
    control.correr(
        [
            ffmpeg, "-y", "-v", "error", "-stats", "-t", f"{t_intro:.6f}", "-i", str(video),
            "-framerate", str(FPS), "-i", str(intro_dir / "%04d.png"),
            "-filter_complex", filtro1, "-map", "[v]", *enc, *fmt, "-an", str(s1),
        ],
        duracion=t_intro,
    )

    # 2) Centro intacto (t_intro .. fin_medio)
    cmd_mid = [ffmpeg, "-y", "-v", "error", "-ss", f"{t_intro:.6f}"]
    if t_outro is not None:
        cmd_mid += ["-to", f"{t_outro:.6f}"]
    cmd_mid += ["-i", str(video), "-c:v", "copy", "-an", *tag_copy, *ts_copy, str(s2)]
    control.correr(cmd_mid)

    partes = [s1, s2]
    # 3) Outro (t_outro .. fin)
    if outro_dir:
        desde_rel = inicio_outro - t_outro
        filtro3 = (
            f"[1:v]scale={ancho}:{alto},setpts=PTS+{desde_rel:.3f}/TB[o];"
            f"[0:v][o]overlay=eof_action=repeat,format=yuv420p[v]"
        )
        control.correr(
            [
                ffmpeg, "-y", "-v", "error", "-stats", "-ss", f"{t_outro:.6f}", "-i", str(video),
                "-framerate", str(FPS), "-i", str(outro_dir / "%04d.png"),
                "-filter_complex", filtro3, "-map", "[v]", *enc, *fmt, "-an", str(s3),
            ],
            duracion=max(0.1, largo - t_outro),
        )
        partes.append(s3)

    lista = tmp / "concat.txt"
    lista.write_text("\n".join(f"file '{p.as_posix()}'" for p in partes), encoding="utf-8")
    audio = _args_audio(hay_audio, congelar)
    control.correr(
        [
            ffmpeg, "-y", "-v", "error", "-stats", "-f", "concat", "-safe", "0", "-i", str(lista),
            "-i", str(video), "-map", "0:v:0", *audio, "-c:v", "copy", "-movflags", "+faststart", str(salida),
        ],
        duracion=largo,
    )

    esperado = largo + (DURACION if congelar else 0)
    real = float(control.correr(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(salida)],
        capturar=True,
    ).strip())
    if abs(real - esperado) > 0.25:
        raise RuntimeError(f"duración inesperada ({real:.2f}s vs {esperado:.2f}s)")

    # Verifica que ambos empalmes decodifiquen limpio
    cortes = [t_intro + (DURACION if congelar else 0)]
    if t_outro is not None:
        cortes.append(t_outro + (DURACION if congelar else 0))
    for corte in cortes:
        try:
            control.correr(
                [ffmpeg, "-v", "error", "-ss", f"{max(0, corte - 0.5):.2f}", "-t", "1.2", "-i", str(salida), "-f", "null", "-"],
            )
        except subprocess.CalledProcessError as e:
            if (e.stderr or "").strip():
                raise RuntimeError(f"empalme inválido cerca de {corte:.1f}s")
            raise RuntimeError(f"empalme inválido cerca de {corte:.1f}s")
    return True


def _codificar_secuencia(ffmpeg, carpeta_png, salida, ancho, alto, cfg):
    """Codifica una secuencia PNG (intro o outro) a MP4 H.264 con audio AAC en silencio."""
    modo = str(cfg.get("codificador") or "auto").lower()
    enc = elegir_codificador(ffmpeg, "h264", None, modo)
    control.correr(
        [
            ffmpeg, "-y", "-v", "error", "-stats",
            "-framerate", str(FPS), "-i", str(carpeta_png / "%04d.png"),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-vf", f"scale={ancho}:{alto},format=yuv420p",
            "-map", "0:v:0", "-map", "1:a:0",
            *enc, "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(salida),
        ],
        duracion=4.0,
    )


def exportar_vista_previa(info, intro_salida, outro_salida, cfg, ancho=1920, alto=1080):
    """Genera solo la intro y la outro, sin el video de la partida."""
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    plantilla = nombre_plantilla(cfg)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        print("Dibujando la intro...")
        control.etapa(0.12, 0.38, "Dibujando la intro")
        generar_intro(info, tmp_path, ancho, plantilla)
        control.etapa(0.50, 0.08, "Codificando la intro")
        _codificar_secuencia(ffmpeg, tmp_path, intro_salida, ancho, alto, cfg)
        print("  Intro:", intro_salida)
        if outro_salida and info.get("final"):
            print("Dibujando la outro...")
            control.etapa(0.58, 0.32, "Dibujando la outro")
            fin = tmp_path / "outro"
            fin.mkdir()
            renderizar_cuadros(info, fin, ancho, "outro.html", OUTRO, plantilla)
            control.etapa(0.90, 0.08, "Codificando la outro")
            _codificar_secuencia(ffmpeg, fin, outro_salida, ancho, alto, cfg)
            print("  Outro:", outro_salida)


def aplicar_overlays(video, info, salida, cfg, clips=None):
    import imageio_ffmpeg  # ffmpeg completo, no el recortado de danser
    ffmpeg, ffprobe = imageio_ffmpeg.get_ffmpeg_exe(), buscar_programa(cfg, "ffprobe")
    meta = json.loads(control.correr([
        ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video),
    ], capturar=True))
    largo, streams = float(meta["format"]["duration"]), meta["streams"]
    v = next(x for x in streams if x["codec_type"] == "video")
    ancho, alto = v["width"], v["height"]
    hay_audio = any(x["codec_type"] == "audio" for x in streams)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        plantilla = nombre_plantilla(cfg)
        print("Dibujando la intro...")
        control.etapa(0.52, 0.14, "Dibujando la intro")
        generar_intro(info, tmp_path, ancho, plantilla)
        fin = None
        if info.get("final"):
            print("Dibujando la outro...")
            control.etapa(0.66, 0.14, "Dibujando la outro")
            fin = tmp_path / "outro"
            fin.mkdir()
            renderizar_cuadros(info, fin, ancho, "outro.html", OUTRO, plantilla)

        if clips:
            print("Exportando intro y outro sueltos...")
            control.etapa(0.80, 0.06, "Exportando intro y outro")
            if clips.get("intro"):
                _codificar_secuencia(ffmpeg, tmp_path, clips["intro"], ancho, alto, cfg)
                print("  Intro:", clips["intro"])
            if clips.get("outro") and fin:
                _codificar_secuencia(ffmpeg, fin, clips["outro"], ancho, alto, cfg)
                print("  Outro:", clips["outro"])

        print("Uniendo al video...")
        control.etapa(0.86, 0.13, "Uniendo el video")
        t_union = time.time()
        try:
            if _unir_por_segmentos(ffmpeg, ffprobe, video, v, largo, ancho, alto, hay_audio, tmp_path, fin, salida, cfg, tmp_path):
                print(f"  Unido en {time.time() - t_union:.1f} s (centro copiado sin recodificar)")
                return
        except Exception as e:
            print(f"  AVISO: unión rápida no disponible ({e}). Recodificando video completo...")

        base, audio = "[0:v]null[b]", (["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000"] if hay_audio else ["-an"])
        if cfg.get("congelar_inicio"):
            base = f"[0:v]tpad=start_duration={DURACION}:start_mode=clone[b]"
            if hay_audio:
                audio = ["-map", "0:a:0", "-af", f"adelay={int(DURACION * 1000)}:all=1", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000"]
        filtro = f"{base};[1:v]scale={ancho}:{alto}[i];[b][i]overlay=eof_action=pass"
        entradas = ["-framerate", str(FPS), "-i", str(tmp_path / "%04d.png")]
        if fin:
            desde = max(0.0, largo + (DURACION if cfg.get("congelar_inicio") else 0) - OUTRO - ANTICIPO_OUTRO)
            entradas += ["-framerate", str(FPS), "-i", str(fin / "%04d.png")]
            filtro += (
                f"[x];[2:v]scale={ancho}:{alto},setpts=PTS+{desde:.3f}/TB[o];"
                f"[x][o]overlay=eof_action=repeat"
            )
        filtro += ",format=yuv420p[v]"
        modo = str(cfg.get("codificador") or "auto").lower()
        enc = elegir_codificador(ffmpeg, "h264", None, modo)
        control.correr(
            [
                ffmpeg, "-y", "-v", "error", "-stats", "-i", str(video),
                *entradas, "-filter_complex", filtro, "-map", "[v]", *audio,
                *enc, "-movflags", "+faststart", str(salida),
            ],
            duracion=largo,
        )
        print(f"  Unido en {time.time() - t_union:.1f} s")
