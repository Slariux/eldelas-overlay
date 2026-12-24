"""Ventana simple para elegir plantilla, exportar intro/outro y lanzar renders o vistas previas."""
import ctypes
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .cli import RAIZ, cargar_config, guardar_opciones, procesar_cola
from .danser import buscar_danser
from .osu_api import crear_sesion
from .overlay import listar_plantillas, nombre_plantilla

WM_DROPFILES = 0x0233
GWL_WNDPROC = -4


def _hwnd_ventana(widget):
    widget.update_idletasks()
    user32, _shell32 = _preparar_apis()
    hwnd = widget.winfo_id()
    padre = user32.GetParent(hwnd)
    return padre or hwnd


def _preparar_apis():
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    user32.GetParent.restype = ctypes.c_void_p
    user32.GetParent.argtypes = [ctypes.c_void_p]
    user32.GetWindowLongPtrW.restype = ctypes.c_void_p
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_void_p
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    user32.CallWindowProcW.restype = ctypes.c_ssize_t
    user32.CallWindowProcW.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t
    ]
    user32.EnumChildWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t]
    shell32.DragAcceptFiles.argtypes = [ctypes.c_void_p, ctypes.c_bool]
    shell32.DragQueryFileW.restype = ctypes.c_uint
    shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint]
    shell32.DragFinish.argtypes = [ctypes.c_void_p]
    return user32, shell32


def _hwnds_ventana(hwnd):
    """La ventana principal y todos sus controles: el arrastre cae sobre el control de debajo."""
    user32, _shell32 = _preparar_apis()
    hwnds = [hwnd]

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_ssize_t)
    def _agregar(hijo, _lparam):
        hwnds.append(hijo)
        return True

    user32.EnumChildWindows(hwnd, _agregar, 0)
    return hwnds


def _rutas_soltadas(hdrop):
    _user32, shell32 = _preparar_apis()
    cantidad = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
    rutas = []
    for i in range(cantidad):
        largo = shell32.DragQueryFileW(hdrop, i, None, 0) + 1
        buf = ctypes.create_unicode_buffer(largo)
        shell32.DragQueryFileW(hdrop, i, buf, largo)
        rutas.append(buf.value)
    return rutas


def _activar_arrastre(widget, al_soltar):
    """Acepta .osr arrastrados sobre la ventana y sus controles, sin paquetes extra."""
    user32, shell32 = _preparar_apis()
    prototipo = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
    guardados = []

    def _enganchar(hwnd):
        shell32.DragAcceptFiles(hwnd, True)
        anterior = user32.GetWindowLongPtrW(hwnd, GWL_WNDPROC)

        def procedimiento(h, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                hdrop = ctypes.c_void_p(wparam)
                try:
                    rutas = _rutas_soltadas(hdrop)
                finally:
                    shell32.DragFinish(hdrop)
                widget.after(0, lambda rutas=rutas: al_soltar(rutas))
                return 0
            return user32.CallWindowProcW(anterior, h, msg, wparam, lparam)

        callback = prototipo(procedimiento)
        user32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, ctypes.cast(callback, ctypes.c_void_p))
        guardados.append((callback, anterior, hwnd))

    for hwnd in _hwnds_ventana(_hwnd_ventana(widget)):
        _enganchar(hwnd)
    # Evita que el recolector libere los WndProc mientras la ventana sigue abierta.
    widget._drop_callbacks = guardados


class Ventana:
    def __init__(self):
        self.cfg = cargar_config()
        self.raiz = tk.Tk()
        self.raiz.title("eldelas overlay")
        self.raiz.geometry("640x520")
        self.raiz.minsize(560, 460)
        self.replays = []
        self.ocupado = False

        marco = ttk.Frame(self.raiz, padding=12)
        marco.pack(fill="both", expand=True)

        ttk.Label(marco, text="Plantilla").grid(row=0, column=0, sticky="w")
        plantillas = listar_plantillas()
        actual = nombre_plantilla(self.cfg)
        if actual not in plantillas:
            plantillas = [actual] + plantillas
        self.plantilla = tk.StringVar(value=actual)
        ttk.Combobox(marco, textvariable=self.plantilla, values=plantillas, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=(8, 0)
        )

        self.exportar = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        ttk.Checkbutton(
            marco, text="Exportar intro y outro sueltas", variable=self.exportar
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        ttk.Label(marco, text="Arrastra uno o varios .osr aquí, o elígelos.").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(12, 4)
        )
        self.lista = tk.Listbox(marco, height=8)
        self.lista.grid(row=3, column=0, columnspan=2, sticky="nsew")

        botones = ttk.Frame(marco)
        botones.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(botones, text="Elegir .osr", command=self.elegir).pack(side="left")
        ttk.Button(botones, text="Quitar", command=self.quitar).pack(side="left", padx=(8, 0))
        ttk.Button(botones, text="Vista previa", command=lambda: self.lanzar(True)).pack(side="right")
        ttk.Button(botones, text="Renderizar", command=lambda: self.lanzar(False)).pack(side="right", padx=(0, 8))

        ttk.Label(marco, text="Cola").grid(row=5, column=0, columnspan=2, sticky="w", pady=(12, 4))
        self.cola = tk.Listbox(marco, height=8)
        self.cola.grid(row=6, column=0, columnspan=2, sticky="nsew")

        marco.columnconfigure(1, weight=1)
        marco.rowconfigure(3, weight=1)
        marco.rowconfigure(6, weight=1)

        self.raiz.after(200, lambda: _activar_arrastre(self.raiz, self.agregar))

    def agregar(self, rutas):
        for ruta in rutas:
            path = Path(ruta)
            if path.suffix.lower() != ".osr":
                continue
            texto = str(path)
            if texto not in self.replays:
                self.replays.append(texto)
                self.lista.insert("end", path.name)

    def elegir(self):
        rutas = filedialog.askopenfilenames(
            title="Elige replays",
            filetypes=[("Replay de osu!", "*.osr")],
            initialdir=str(RAIZ),
        )
        self.agregar(rutas)

    def quitar(self):
        seleccion = list(self.lista.curselection())
        for i in reversed(seleccion):
            self.lista.delete(i)
            del self.replays[i]

    def lanzar(self, vista_previa):
        if self.ocupado:
            return
        if not self.replays:
            messagebox.showinfo("eldelas overlay", "Elige o arrastra al menos un .osr.")
            return
        try:
            self.cfg = guardar_opciones(self.plantilla.get(), self.exportar.get())
        except SystemExit as e:
            messagebox.showerror("eldelas overlay", str(e))
            return
        self.ocupado = True
        self.cola.delete(0, "end")
        for ruta in self.replays:
            self.cola.insert("end", f"pendiente: {Path(ruta).name}")
        threading.Thread(target=self._trabajar, args=(list(self.replays), vista_previa), daemon=True).start()

    def _trabajar(self, rutas, vista_previa):
        try:
            cfg = dict(self.cfg)
            if not vista_previa:
                cfg["danser_dir"] = buscar_danser(cfg, RAIZ)
            sesion = crear_sesion(cfg)
            resultados = []
            for i, ruta in enumerate(rutas):
                self.raiz.after(0, lambda i=i, ruta=ruta: self._marcar(i, f"en curso: {Path(ruta).name}"))
                parcial = procesar_cola([ruta], cfg, sesion, vista_previa=vista_previa)
                resultados.extend(parcial)
                ok = parcial[0][1]
                texto = f"terminó: {Path(ruta).name}" if ok else f"falló: {Path(ruta).name}"
                self.raiz.after(0, lambda i=i, texto=texto: self._marcar(i, texto))
        except (Exception, SystemExit) as e:
            self.raiz.after(0, lambda: messagebox.showerror("eldelas overlay", str(e)))
        finally:
            self.raiz.after(0, self._libre)

    def _marcar(self, indice, texto):
        self.cola.delete(indice)
        self.cola.insert(indice, texto)

    def _libre(self):
        self.ocupado = False

    def correr(self):
        self.raiz.mainloop()


def abrir_ventana():
    Ventana().correr()
