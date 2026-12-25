"""Cliente de la API v2 de osu! y descarga automática de mapas faltantes."""
import base64
import hashlib
import io
import json
import os
import re
import time
import zipfile
from datetime import datetime
from pathlib import Path

import requests

from .replay import ajustar_dificultad, leer_replay, normalizar_grado, siglas_mods, texto_mods, tiempo_relativo

API = "https://osu.ppy.sh/api/v2"
# .osz oficial: API (OAuth) y web. El .osu suelto sí es público, pero danser necesita el pack.
OFICIAL_OSZ = (
    "https://osu.ppy.sh/api/v2/beatmapsets/{}/download",
    "https://osu.ppy.sh/beatmapsets/{}/download?noVideo=1",
)
OFICIAL_OSU = "https://osu.ppy.sh/osu/{}"
ESPEJOS = (
    "https://catboy.best/d/{}",
    "https://api.nerinyan.moe/d/{}",
    "https://osu.direct/api/d/{}",
)
USER_AGENT = "eldelas-overlay/1.0"
REINTENTOS = (429, 500, 502, 503, 504)


def _pedir(sesion, metodo, url, **kw):
    """Reintenta cortes de red y errores temporales; el resto se devuelve tal cual."""
    ultimo = None
    for intento in range(3):
        try:
            resp = sesion.request(metodo, url, **kw)
        except requests.RequestException as e:
            ultimo = e
            if intento == 2:
                raise
            time.sleep(1.2 * (intento + 1))
            continue
        if resp.status_code in REINTENTOS and intento < 2:
            time.sleep(1.2 * (intento + 1))
            continue
        return resp
    raise ultimo


def crear_sesion(cfg):
    """Abre una sesión OAuth reutilizable para uno o varios replays."""
    if not str(cfg.get("client_id") or "").strip() or not str(cfg.get("client_secret") or "").strip():
        raise SystemExit("Faltan client_id o client_secret en config.json.")
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    r = _pedir(
        s,
        "POST",
        "https://osu.ppy.sh/oauth/token",
        timeout=30,
        data={
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "grant_type": "client_credentials",
            "scope": "public",
        },
    )
    if not r.ok:
        raise SystemExit("La API rechazó la clave. Revisa config.json.")
    token = r.json().get("access_token")
    if not token:
        raise SystemExit("La API no devolvió un token. Revisa config.json.")
    s.headers["Authorization"] = "Bearer " + token
    return s


def _carpeta_songs(cfg):
    base = Path(cfg["danser_dir"])
    perfil = base / "settings" / f"{cfg.get('perfil_danser') or 'default'}.json"
    ruta = ""
    if perfil.exists():
        ruta = json.loads(perfil.read_text(encoding="utf-8-sig")).get("General", {}).get("OsuSongsDir", "")
    songs = base / (ruta or Path(os.environ.get("LOCALAPPDATA", "")) / "osu!" / "Songs")
    if not songs.is_dir():
        raise SystemExit(
            f"No existe la carpeta Songs que usa danser: {songs}\nCorrígela en los ajustes de danser."
        )
    return songs


def _osu_local(songs, conjunto, md5):
    for carpeta in songs.glob(f"{conjunto} *"):
        for archivo in carpeta.glob("*.osu"):
            if hashlib.md5(archivo.read_bytes()).hexdigest() == md5:
                return archivo
    return None


def _osz_coincide(contenido, md5):
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        return any(
            n.endswith(".osu") and hashlib.md5(z.read(n)).hexdigest() == md5
            for n in z.namelist()
        )


def _bajar_osz(sesion, url, md5):
    """Descarga un .osz y exige que algún .osu coincida con el MD5 del replay."""
    r = _pedir(sesion, "GET", url, timeout=180)
    r.raise_for_status()
    if not r.content or not _osz_coincide(r.content, md5):
        return None
    return r.content


def _bajar_osu_oficial(beatmap_id, md5):
    """Descarga el .osu oficial y comprueba el MD5 del replay."""
    sesion = requests.Session()
    sesion.headers["User-Agent"] = USER_AGENT
    r = _pedir(sesion, "GET", OFICIAL_OSU.format(beatmap_id), timeout=30)
    r.raise_for_status()
    if not r.content or hashlib.md5(r.content).hexdigest() != md5:
        return None
    return r.content


def asegurar_mapa(cfg, beatmap, md5, sesion=None):
    """Si falta la versión exacta del mapa, la descarga a Songs; danser la descomprime solo."""
    songs = _carpeta_songs(cfg)
    conjunto = beatmap["beatmapset_id"]
    local = _osu_local(songs, conjunto, md5)
    if local:
        return local
    bs = beatmap["beatmapset"]
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", f"{conjunto} {bs['artist']} - {bs['title']}")[:120].rstrip(". ")
    destino = songs / f"{nombre} (auto).osz"

    oficiales = requests.Session()
    oficiales.headers["User-Agent"] = USER_AGENT
    print("No tienes el mapa. Descargando de osu.ppy.sh...")
    for plantilla in OFICIAL_OSZ:
        url = plantilla.format(conjunto)
        cliente = sesion if (sesion is not None and "/api/v2/" in url) else oficiales
        try:
            contenido = _bajar_osz(cliente, url, md5)
            if contenido:
                destino.write_bytes(contenido)
                print("  Mapa descargado.")
                return _osu_local(songs, conjunto, md5)
            print("  La descarga oficial no trajo un .osz con el MD5 del replay.")
        except (requests.RequestException, zipfile.BadZipFile) as e:
            print(f"  Falló: {e}")

    try:
        osu_oficial = _bajar_osu_oficial(beatmap["id"], md5)
        if osu_oficial:
            print("  El .osu oficial coincide; falta el pack con audio.")
        else:
            print("  El .osu oficial no coincide con la versión del replay.")
    except requests.RequestException as e:
        print(f"  Falló el .osu oficial: {e}")

    espejos = requests.Session()
    espejos.headers["User-Agent"] = USER_AGENT
    for espejo in ESPEJOS:
        url = espejo.format(conjunto)
        print(f"Descargando de {url.split('/')[2]}...")
        try:
            contenido = _bajar_osz(espejos, url, md5)
            if not contenido:
                print("  Esa copia no coincide con la versión del replay.")
                continue
        except (requests.RequestException, zipfile.BadZipFile) as e:
            print(f"  Falló: {e}")
            continue
        destino.write_bytes(contenido)
        print("  Mapa descargado.")
        return _osu_local(songs, conjunto, md5)
    raise SystemExit("No pude descargar el mapa. Bájalo desde osu! y vuelve a intentar.")


def _avatar_sin_perfil():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128">'
        '<rect width="128" height="128" fill="#555b66"/>'
        '<text x="64" y="90" font-size="72" font-family="Arial" fill="#fff" text-anchor="middle">?</text>'
        "</svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _mods_score(raw):
    siglas = set()
    for m in raw or []:
        acronimo = m if isinstance(m, str) else (m or {}).get("acronym")
        if acronimo and acronimo != "CL":
            siglas.add(acronimo)
    return siglas


def pp_publicado(sesion, nombre, mapa_id, play, mods):
    """PP oficial de osu! si este mismo score ya está publicado. Si no, None."""
    if not sesion or not nombre or not mapa_id:
        return None
    resp_u = _pedir(
        sesion, "GET", f"{API}/users/{requests.utils.quote(nombre)}/osu",
        params={"key": "username"}, timeout=30,
    )
    if not resp_u.ok:
        return None
    uid = (resp_u.json() or {}).get("id")
    if not uid:
        return None
    resp = _pedir(
        sesion, "GET", f"{API}/beatmaps/{mapa_id}/scores/users/{uid}/all", timeout=30,
    )
    if not resp.ok:
        return None
    wanted = set(siglas_mods(mods))
    for x in (resp.json() or {}).get("scores") or []:
        score = x.get("classic_total_score") or x.get("score") or x.get("total_score")
        if score != play.get("score") or x.get("max_combo") != play.get("combo"):
            continue
        if _mods_score(x.get("mods")) != wanted:
            continue
        if x.get("pp") is None:
            continue
        return float(x["pp"])
    return None


def obtener_datos(replay, cfg, sesion=None):
    md5, nombre, mods, play = leer_replay(replay)
    s = sesion or crear_sesion(cfg)

    def pedir(metodo, url, **kw):
        resp = _pedir(s, metodo, API + url, timeout=30, **kw)
        if not resp.ok:
            raise SystemExit(f"Error {resp.status_code} de la API en {url}")
        return resp.json()

    resp_u = _pedir(
        s, "GET", f"{API}/users/{requests.utils.quote(nombre)}/osu", params={"key": "username"}, timeout=30
    )
    if resp_u.status_code == 404:  # restringido o con nombre cambiado: se sigue solo con lo del replay
        print(f"No hay perfil público de {nombre}; la intro saldrá sin sus estadísticas.")
        u = {"username": nombre, "avatar_url": _avatar_sin_perfil(), "country_code": "", "statistics": {}}
    elif resp_u.ok:
        u = resp_u.json()
    else:
        raise SystemExit(f"Error {resp_u.status_code} de la API al buscar el usuario")

    b = pedir("GET", "/beatmaps/lookup", params={"checksum": md5})
    osu_local = asegurar_mapa(cfg, b, md5, s)
    bs, st = b["beatmapset"], u["statistics"]
    estrellas = pedir(
        "POST",
        f"/beatmaps/{b['id']}/attributes",
        json={"mods": mods & (2 | 16 | 64 | 256 | 1024), "ruleset": "osu"},
    )["attributes"]["star_rating"]

    meses = u.get("monthly_playcounts") or []
    etiquetas, visto = [], None
    for i, m in enumerate(meses):
        anio = m["start_date"][:4]
        if anio != visto and int(anio) % 2 == 0:
            etiquetas.append([i, anio])
        visto = anio

    if osu_local and osu_local.is_file():
        osu_txt = osu_local.read_bytes().decode("utf-8-sig", "replace")
    else:
        mapa_osu = _pedir(
            requests.Session(),
            "GET",
            f"https://osu.ppy.sh/osu/{b['id']}",
            timeout=30,
            headers={"User-Agent": USER_AGENT},
        )
        if not mapa_osu.ok or not mapa_osu.content:
            raise SystemExit("No pude descargar el archivo del mapa.")
        osu_txt = mapa_osu.content.decode("utf-8-sig", "replace")

    badges = u.get("badges") or []
    top = []
    mejores = pedir("GET", f"/users/{u['id']}/scores/best", params={"mode": "osu", "limit": 100}) if "id" in u else []
    for x in mejores:
        fecha = x.get("ended_at") or x.get("created_at")
        top.append(dict(
            mapa_id=x["beatmap"]["id"],
            titulo=x["beatmapset"]["title"],
            mini=x["beatmapset"]["covers"]["list@2x"],
            pp=x.get("pp") or 0,
            grado=normalizar_grado(x["rank"]),
            hace=tiempo_relativo(datetime.fromisoformat(fecha.replace("Z", "+00:00"))),
            mods=[
                m if isinstance(m, str) else m["acronym"]
                for m in x["mods"]
                if m != "CL" and not (isinstance(m, dict) and m["acronym"] == "CL")
            ],
        ))

    return {
        "play": play,
        "top": top,
        "jugador": dict(
            sin_perfil="id" not in u,
            nombre=u["username"],
            avatar=u["avatar_url"],
            cover=u.get("cover_url"),
            pais=u["country_code"],
            rank=st.get("global_rank"),
            rank_pais=st.get("country_rank"),
            pp=st.get("pp"),
            partidas=st.get("play_count"),
            horas=(st.get("play_time") or 0) / 3600,
            historial=[m["count"] for m in meses],
            etiquetas=etiquetas,
            n_badges=len(badges),
            badges=[x["image_url"] for x in badges[:4]],
        ),
        "mapa": dict(
            ajustar_dificultad(b, mods),
            id=b["id"],
            max_combo=b.get("max_combo"),
            fondo=f"https://assets.ppy.sh/beatmaps/{bs['id']}/covers/fullsize.jpg",
            titulo=bs["title"],
            artista=bs["artist"],
            dificultad=b["version"],
            cover=bs["covers"]["cover@2x"],
            miniatura=bs["covers"]["list@2x"],
            mapper=bs["creator"],
            mapper_avatar=f"https://a.ppy.sh/{bs['user_id']}",
            favs=bs["favourite_count"],
            plays=bs["play_count"],
            estrellas=estrellas,
            osu=osu_txt,
            mods_bits=mods & (2 | 16 | 64 | 256 | 1024),
            mods=texto_mods(mods),
        ),
    }
