"""Ventana simple para elegir plantilla, exportar intro/outro y lanzar renders o vistas previas."""
import ctypes
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import control
from .cli import RAIZ, cargar_config, guardar_opciones, procesar_cola
from .danser import buscar_danser
from .osu_api import crear_sesion
from .overlay import listar_plantillas, nombre_plantilla

FONDO = "#141820"
PANEL = "#1d2433"
TEXTO = "#f4f1e8"
SUAVE = "#b7c0d1"
ACENTO = "#e2b84a"
PELIGRO = "#d26565"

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
        self.raiz.geometry("780x640")
        self.raiz.minsize(680, 560)
        self.raiz.configure(bg=FONDO)
        self.replays = []
        self.ocupado = False
        self._estilo()

        marco = tk.Frame(self.raiz, bg=FONDO, padx=18, pady=16)
        marco.pack(fill="both", expand=True)

        tk.Label(marco, text="eldelas overlay", bg=FONDO, fg=ACENTO, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(
            marco, text="Elige la plantilla, arrastra los .osr y renderiza o mira la vista previa.",
            bg=FONDO, fg=SUAVE, font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(0, 12))

        opciones = tk.Frame(marco, bg=PANEL, padx=12, pady=10)
        opciones.pack(fill="x")
        tk.Label(opciones, text="Plantilla", bg=PANEL, fg=TEXTO, font=("Segoe UI", 10)).grid(row=0, column=0, sticky="w")
        plantillas = listar_plantillas()
        actual = nombre_plantilla(self.cfg)
        if actual not in plantillas:
            plantillas = [actual] + plantillas
        self.plantilla = tk.StringVar(value=actual)
        ttk.Combobox(opciones, textvariable=self.plantilla, values=plantillas, state="readonly", width=22).grid(
            row=0, column=1, sticky="w", padx=(10, 0)
        )
        self.exportar = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        tk.Checkbutton(
            opciones, text="Exportar intro y outro sueltas", variable=self.exportar,
            bg=PANEL, fg=TEXTO, selectcolor=FONDO, activebackground=PANEL, activeforeground=TEXTO,
            font=("Segoe UI", 10),
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        tk.Label(marco, text="Replays", bg=FONDO, fg=TEXTO, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(14, 4))
        tk.Label(marco, text="Arrastra uno o varios .osr aquí, o elígelos.", bg=FONDO, fg=SUAVE, font=("Segoe UI", 9)).pack(anchor="w")
        self.lista = tk.Listbox(
            marco, height=6, bg="#10141c", fg=TEXTO, selectbackground=ACENTO, selectforeground="#1a1408",
            highlightthickness=0, relief="flat", font=("Segoe UI", 10),
        )
        self.lista.pack(fill="both", expand=True, pady=(6, 0))

        botones = tk.Frame(marco, bg=FONDO)
        botones.pack(fill="x", pady=(10, 0))
        self._boton(botones, "Elegir .osr", self.elegir).pack(side="left")
        self._boton(botones, "Quitar", self.quitar).pack(side="left", padx=(8, 0))
        self.boton_cancelar = self._boton(botones, "Cancelar", self.cancelar, peligro=True)
        self.boton_cancelar.pack(side="right")
        self.boton_cancelar.configure(state="disabled")
        self._boton(botones, "Renderizar", lambda: self.lanzar(False), acento=True).pack(side="right", padx=(0, 8))
        self._boton(botones, "Vista previa", lambda: self.lanzar(True)).pack(side="right", padx=(0, 8))

        progreso = tk.Frame(marco, bg=FONDO)
        progreso.pack(fill="x", pady=(12, 0))
        self.estado = tk.StringVar(value="Listo para renderizar.")
        tk.Label(progreso, textvariable=self.estado, bg=FONDO, fg=SUAVE, font=("Segoe UI", 9)).pack(anchor="w")
        self.barra = ttk.Progressbar(progreso, maximum=100, mode="determinate")
        self.barra.pack(fill="x", pady=(4, 0))

        tk.Label(marco, text="Cola", bg=FONDO, fg=TEXTO, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(12, 4))
        self.cola = tk.Listbox(
            marco, height=5, bg="#10141c", fg=TEXTO, selectbackground=ACENTO, selectforeground="#1a1408",
            highlightthickness=0, relief="flat", font=("Segoe UI", 10),
        )
        self.cola.pack(fill="both", expand=True)

        self.raiz.after(200, lambda: _activar_arrastre(self.raiz, self.agregar))

    def _estilo(self):
        estilo = ttk.Style(self.raiz)
        estilo.theme_use("clam")
        estilo.configure("TCombobox", fieldbackground="#10141c", background=PANEL, foreground=TEXTO)
        estilo.configure(
            "Horizontal.TProgressbar", troughcolor="#10141c", background=ACENTO, bordercolor=PANEL, lightcolor=ACENTO, darkcolor=ACENTO
        )

    def _boton(self, padre, texto, comando, acento=False, peligro=False):
        fondo = ACENTO if acento else (PELIGRO if peligro else "#2a3346")
        color = "#1a1408" if acento else TEXTO
        return tk.Button(
            padre, text=texto, command=comando, bg=fondo, fg=color, activebackground=fondo, activeforeground=color,
            relief="flat", padx=12, pady=5, font=("Segoe UI", 10), cursor="hand2",
        )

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
        self.boton_cancelar.configure(state="normal")
        self.barra["value"] = 0
        self.estado.set("Preparando...")
        control.reiniciar()
        control.al_avanzar(self._progreso_hilo)
        self.cola.delete(0, "end")
        for ruta in self.replays:
            self.cola.insert("end", f"pendiente: {Path(ruta).name}")
        threading.Thread(target=self._trabajar, args=(list(self.replays), vista_previa), daemon=True).start()

    def cancelar(self):
        if not self.ocupado:
            return
        self.estado.set("Cancelando...")
        self.boton_cancelar.configure(state="disabled")
        control.pedir_cancelacion()

    def _progreso_hilo(self, valor, texto):
        self.raiz.after(0, lambda: self._mostrar_progreso(valor, texto))

    def _mostrar_progreso(self, valor, texto):
        if not self.ocupado:
            return
        self.barra["value"] = round(valor * 100)
        if texto:
            self.estado.set(texto)

    def _trabajar(self, rutas, vista_previa):
        try:
            cfg = dict(self.cfg)
            if not vista_previa:
                cfg["danser_dir"] = buscar_danser(cfg, RAIZ)
            sesion = crear_sesion(cfg)
            total = len(rutas)
            hubo_fallo = False
            for i, ruta in enumerate(rutas):
                if control.cancelado():
                    raise control.Cancelado("Render cancelado.")
                self.raiz.after(0, lambda i=i, ruta=ruta: self._marcar(i, f"en curso: {Path(ruta).name}"))
                base = i / total
                control.al_avanzar(lambda valor, texto, base=base, total=total: self._progreso_hilo((base + valor) / total, texto))
                try:
                    parcial = procesar_cola([ruta], cfg, sesion, vista_previa=vista_previa)
                except control.Cancelado:
                    self.raiz.after(0, lambda i=i, ruta=ruta: self._marcar(i, f"cancelado: {Path(ruta).name}"))
                    for j in range(i + 1, total):
                        self.raiz.after(0, lambda j=j, rutas=rutas: self._marcar(j, f"cancelado: {Path(rutas[j]).name}"))
                    raise
                ok = parcial[0][1]
                if ok:
                    texto = f"terminó: {Path(ruta).name}"
                else:
                    hubo_fallo = True
                    texto = f"falló: {Path(ruta).name}"
                    detalle = parcial[0][2]
                    self.raiz.after(0, lambda detalle=detalle: self.estado.set(f"Error: {detalle}"))
                    self.raiz.after(0, lambda detalle=detalle: messagebox.showerror("eldelas overlay", detalle))
                self.raiz.after(0, lambda i=i, texto=texto: self._marcar(i, texto))
            if not hubo_fallo:
                self.raiz.after(0, lambda: self._mostrar_progreso(1, "Terminado."))
        except control.Cancelado:
            self.raiz.after(0, lambda: self.estado.set("Cancelado."))
        except (Exception, SystemExit) as e:
            self.raiz.after(0, lambda: self.estado.set(f"Error: {e}"))
            self.raiz.after(0, lambda: messagebox.showerror("eldelas overlay", str(e)))
        finally:
            control.al_avanzar(None)
            self.raiz.after(0, self._libre)

    def _marcar(self, indice, texto):
        self.cola.delete(indice)
        self.cola.insert(indice, texto)

    def _libre(self):
        self.ocupado = False
        self.boton_cancelar.configure(state="disabled")

    def correr(self):
        self.raiz.mainloop()


def abrir_ventana():
    Ventana().correr()
