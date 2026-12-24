"""Lectura de archivos de replay (.osr) y cálculo de atributos con mods."""
import struct
from datetime import datetime, timedelta, timezone

MODS = [
    (1, "NF"), (2, "EZ"), (8, "HD"), (16, "HR"), (32, "SD"),
    (64, "DT"), (256, "HT"), (512, "NC"), (1024, "FL"),
]


def siglas_mods(mods):
    return [
        n for v, n in MODS
        if mods & v and not (n == "DT" and mods & 512) and not (n == "SD" and mods & 16384)
    ]


def texto_mods(mods):
    return "".join(siglas_mods(mods))


def tiempo_relativo(fecha):
    seg = max(0, (datetime.now(timezone.utc) - fecha).total_seconds())
    for largo, u in ((31536000, "y"), (2592000, "mo"), (86400, "d"), (3600, "h"), (60, "min")):
        if seg >= largo:
            return f"{int(seg // largo)}{u}"
    return "now"


def normalizar_grado(g):
    g = g.upper()
    return "SS" if g.startswith(("SS", "X")) else g[:1]


def leer_replay(ruta):
    try:
        with open(ruta, "rb") as f:
            def num(fmt):
                datos = f.read(struct.calcsize(fmt))
                if len(datos) < struct.calcsize(fmt):
                    raise SystemExit("El replay está incompleto o dañado.")
                return struct.unpack(fmt, datos)[0]

            def texto():
                marca = f.read(1)
                if marca != b"\x0b":
                    return ""
                largo = desp = 0
                while True:
                    b = f.read(1)
                    if not b:
                        raise SystemExit("El replay está incompleto o dañado.")
                    largo |= (b[0] & 127) << desp
                    desp += 7
                    if b[0] < 128:
                        crudo = f.read(largo)
                        if len(crudo) < largo:
                            raise SystemExit("El replay está incompleto o dañado.")
                        return crudo.decode("utf-8")

            if num("<B") != 0:
                raise SystemExit("Solo sirve para osu!standard.")
            num("<i")
            md5 = texto()
            jugador = texto()
            texto()
            n300, n100, n50, _, _, miss = (num("<H") for _ in range(6))
            score, combo = num("<i"), num("<H")
            num("<B")
            mods = num("<i")
            texto()
            fecha = datetime(1, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=num("<q") // 10)
            acc = 100 * (300 * n300 + 100 * n100 + 50 * n50) / max(1, 300 * (n300 + n100 + n50 + miss))
            play = dict(
                n300=n300, n100=n100, n50=n50, miss=miss, score=score,
                combo=combo, acc=acc, hace=tiempo_relativo(fecha), mods=siglas_mods(mods),
            )
            return md5, jugador, mods, play
    except (OSError, struct.error, UnicodeDecodeError):
        raise SystemExit("El replay está incompleto o dañado.")


def ajustar_dificultad(mapa, mods):
    ar, od, cs, hp = mapa["ar"], mapa["accuracy"], mapa["cs"], mapa["drain"]
    if mods & 16:
        ar, od, hp, cs = min(ar * 1.4, 10), min(od * 1.4, 10), min(hp * 1.4, 10), min(cs * 1.3, 10)
    if mods & 2:
        ar, od, hp, cs = ar / 2, od / 2, hp / 2, cs / 2
    vel = 1.5 if mods & (64 | 512) else 0.75 if mods & 256 else 1
    ar_ms = (1200 + 120 * (5 - ar) if ar < 5 else 1200 - 150 * (ar - 5)) / vel
    od_ms = (80 - 6 * od) / vel
    ar = 5 + (1200 - ar_ms) / (120 if ar_ms > 1200 else 150)
    return dict(
        ar=ar, od=(80 - od_ms) / 6, cs=cs, hp=hp,
        ar_ms=round(ar_ms), od_ms=round(od_ms, 1), bpm=mapa["bpm"] * vel,
    )
