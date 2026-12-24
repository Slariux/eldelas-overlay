"""Abre la ventana sin consola y muestra el error si no puede arrancar."""
import ctypes
import sys
import traceback


def _avisar(texto):
    ctypes.windll.user32.MessageBoxW(None, str(texto), "eldelas overlay", 0x10)


def main():
    try:
        from .cli import main as iniciar
        iniciar([])
    except SystemExit:
        raise
    except Exception:
        _avisar(traceback.format_exc())
        raise SystemExit(1)


if __name__ == "__main__":
    main()
