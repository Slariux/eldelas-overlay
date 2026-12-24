"""Cancelación y progreso del render en curso."""
import re
import subprocess
import sys
import threading
import time

# Evita que danser, ffmpeg y taskkill abran una consola propia.
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0

_cancelar = threading.Event()
_procesos = []
_candado = threading.Lock()
_aviso = None
_etapa = (0.0, 1.0, "")


class Cancelado(Exception):
    """El usuario detuvo el render."""


def reiniciar():
    _cancelar.clear()


def cancelado():
    return _cancelar.is_set()


def comprobar():
    if _cancelar.is_set():
        raise Cancelado("Render cancelado.")


def al_avanzar(aviso):
    global _aviso
    _aviso = aviso


def informar(valor, texto=""):
    if _aviso:
        _aviso(max(0.0, min(1.0, float(valor))), texto)


def etapa(base, tramo, texto):
    global _etapa
    _etapa = (float(base), float(tramo), texto)
    informar(base, texto)


def avance_etapa(fraccion, texto=None):
    base, tramo, actual = _etapa
    informar(base + tramo * max(0.0, min(1.0, float(fraccion))), texto or actual)


def registrar(proceso):
    with _candado:
        _procesos.append(proceso)


def olvidar(proceso):
    with _candado:
        if proceso in _procesos:
            _procesos.remove(proceso)


def matar_arbol(pid):
    if not pid:
        return
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        capture_output=True, text=True, creationflags=SIN_VENTANA,
    )


def pedir_cancelacion():
    _cancelar.set()
    with _candado:
        vivos = list(_procesos)
    for proceso in vivos:
        matar_arbol(getattr(proceso, "pid", None))


def correr(cmd, check=True, capturar=False, duracion=None, binario=False):
    """Ejecuta un proceso y lo corta si se pide cancelar."""
    comprobar()
    p = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE if capturar else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=not binario,
        encoding=None if binario else "utf-8",
        errors=None if binario else "replace",
        creationflags=SIN_VENTANA,
    )
    registrar(p)
    errores = []
    salida = []

    def _leer_error():
        if not p.stderr:
            return
        for linea in p.stderr:
            texto = linea.decode("utf-8", "replace") if isinstance(linea, bytes) else linea
            errores.append(texto)
            if duracion:
                marca = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", texto)
                if marca:
                    segundos = int(marca.group(1)) * 3600 + int(marca.group(2)) * 60 + float(marca.group(3))
                    avance_etapa(min(1.0, segundos / max(duracion, 0.1)))

    def _leer_salida():
        if capturar and p.stdout:
            salida.append(p.stdout.read())

    lector = threading.Thread(target=_leer_error, daemon=True)
    lector_salida = threading.Thread(target=_leer_salida, daemon=True)
    lector.start()
    lector_salida.start()
    try:
        while p.poll() is None:
            if cancelado():
                matar_arbol(p.pid)
                raise Cancelado("Render cancelado.")
            time.sleep(0.1)
        lector.join(timeout=2)
        lector_salida.join(timeout=5)
        codigo = p.wait()
    finally:
        olvidar(p)
    if cancelado():
        raise Cancelado("Render cancelado.")
    texto_salida = salida[0] if salida else (b"" if binario else "")
    if check and codigo:
        raise subprocess.CalledProcessError(codigo, cmd, output=texto_salida, stderr="".join(errores))
    if capturar:
        return texto_salida
    return codigo
