"""Ventana con pestañas Render y Configuración."""
import ctypes
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import control
from .cli import RAIZ, cargar_config, guardar_configuracion, guardar_opciones, procesar_cola
from .danser import buscar_danser
from .osu_api import crear_sesion
from .overlay import listar_plantillas, nombre_plantilla

# Paleta de templates/neon: fondo casi negro, tarjetas azul oscuro y borde cian.
FONDO = "#05060a"
PANEL = "#0d1520"
PANEL_ALTO = "#122033"
CAMPO = "#070b12"
TEXTO = "#f4fbff"
SUAVE = "#a6d8f5"
ACENTO = "#5ec8ff"
ACENTO_OSCURO = "#1a6f9c"
BRILLO = "#7ad4ff"
PELIGRO = "#ff5d6c"
PELIGRO_OSCURO = "#8a2430"
FUENTE = "Segoe UI"
ICONO_PNG = RAIZ / "icono.png"
ICONO_ICO = RAIZ / "icono.ico"


def _id_app_windows():
    """Hace que la barra de tareas use el icono de esta ventana, no el de Python."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Slariux.eldelas.overlay")
    except Exception:
        pass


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
        self.cfg = cargar_config(permitir_falta=True)
        _id_app_windows()
        self.raiz = tk.Tk()
        self.raiz.title("eldelas overlay")
        self.raiz.geometry("940x860")
        self.raiz.minsize(820, 740)
        self.raiz.configure(bg=FONDO)
        self.replays = []
        self.ocupado = False
        self._estilo()
        self._poner_icono()

        marco = tk.Frame(self.raiz, bg=FONDO, padx=22, pady=18)
        marco.pack(fill="both", expand=True)

        cabecera = tk.Frame(marco, bg=FONDO)
        cabecera.pack(fill="x")
        if self._icono_ui is not None:
            tk.Label(cabecera, image=self._icono_ui, bg=FONDO).pack(side="left", padx=(0, 12))
        textos = tk.Frame(cabecera, bg=FONDO)
        textos.pack(side="left", fill="x", expand=True)
        tk.Label(textos, text="eldelas overlay", bg=FONDO, fg=ACENTO, font=(FUENTE, 22, "bold")).pack(anchor="w")
        tk.Label(
            textos, text="Renderiza el replay o guarda la configuración. Los videos quedan en videos/.",
            bg=FONDO, fg=SUAVE, font=(FUENTE, 10),
        ).pack(anchor="w", pady=(2, 0))
        tk.Frame(marco, bg=ACENTO, height=2).pack(fill="x", pady=(12, 14))

        self.pestanas = ttk.Notebook(marco)
        self.pestanas.pack(fill="both", expand=True)
        self.tab_render = tk.Frame(self.pestanas, bg=FONDO, padx=6, pady=12)
        self.tab_config = tk.Frame(self.pestanas, bg=FONDO, padx=6, pady=12)
        self.pestanas.add(self.tab_render, text="  Render  ")
        self.pestanas.add(self.tab_config, text="  Configuración  ")
        self._armar_render(self.tab_render)
        self._armar_config(self.tab_config)

        self.raiz.after(200, lambda: _activar_arrastre(self.raiz, self.agregar))

    def _estilo(self):
        estilo = ttk.Style(self.raiz)
        estilo.theme_use("clam")
        estilo.configure(
            "TCombobox",
            fieldbackground=CAMPO, background=PANEL_ALTO, foreground=TEXTO,
            arrowcolor=ACENTO, bordercolor=ACENTO_OSCURO, lightcolor=PANEL, darkcolor=PANEL,
        )
        estilo.map(
            "TCombobox",
            fieldbackground=[("readonly", CAMPO)],
            foreground=[("readonly", TEXTO)],
            selectbackground=[("readonly", CAMPO)],
            selectforeground=[("readonly", TEXTO)],
            bordercolor=[("focus", ACENTO)],
        )
        estilo.configure("TNotebook", background=FONDO, borderwidth=0)
        estilo.configure(
            "TNotebook.Tab", background=PANEL, foreground=SUAVE, padding=(18, 8),
            font=(FUENTE, 10, "bold"), borderwidth=0,
        )
        estilo.map(
            "TNotebook.Tab",
            background=[("selected", ACENTO), ("active", PANEL_ALTO)],
            foreground=[("selected", "#041018"), ("active", TEXTO)],
        )
        estilo.configure(
            "Horizontal.TProgressbar",
            troughcolor=CAMPO, background=ACENTO, bordercolor=ACENTO_OSCURO,
            lightcolor=BRILLO, darkcolor=ACENTO, thickness=10,
        )
        estilo.configure(
            "Vertical.TScrollbar",
            background=PANEL_ALTO, troughcolor=CAMPO, bordercolor=FONDO,
            arrowcolor=ACENTO, lightcolor=PANEL, darkcolor=PANEL,
        )

    def _poner_icono(self):
        self._icono_ventana = None
        self._icono_ui = None
        if ICONO_ICO.is_file():
            try:
                self.raiz.iconbitmap(str(ICONO_ICO))
            except tk.TclError:
                pass
        if ICONO_PNG.is_file():
            try:
                self._icono_ventana = tk.PhotoImage(file=str(ICONO_PNG))
                self.raiz.iconphoto(True, self._icono_ventana)
                self._icono_ui = self._icono_ventana.subsample(16, 16)
            except tk.TclError:
                self._icono_ventana = None
                self._icono_ui = None

    def _tarjeta(self, padre, padx=14, pady=12):
        caja = tk.Frame(
            padre, bg=PANEL, padx=padx, pady=pady,
            highlightthickness=2, highlightbackground=ACENTO_OSCURO, highlightcolor=ACENTO,
        )
        return caja

    def _armar_render(self, marco):
        opciones = self._tarjeta(marco)
        opciones.pack(fill="x")
        tk.Label(opciones, text="PLANTILLA", bg=PANEL, fg=SUAVE, font=(FUENTE, 8, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        plantillas = self._plantillas()
        self.plantilla = tk.StringVar(value=nombre_plantilla(self.cfg))
        self.combo_plantilla = ttk.Combobox(
            opciones, textvariable=self.plantilla, values=plantillas, state="readonly", width=22
        )
        self.combo_plantilla.grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.exportar = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        tk.Checkbutton(
            opciones, text="Exportar intro y outro sueltas", variable=self.exportar,
            bg=PANEL, fg=TEXTO, selectcolor=CAMPO, activebackground=PANEL, activeforeground=TEXTO,
            font=(FUENTE, 10),
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))

        tk.Label(marco, text="Replays", bg=FONDO, fg=TEXTO, font=(FUENTE, 12, "bold")).pack(anchor="w", pady=(16, 2))
        tk.Label(
            marco, text="Arrastra uno o varios .osr aquí, o elígelos.",
            bg=FONDO, fg=SUAVE, font=(FUENTE, 9),
        ).pack(anchor="w")
        lista_caja = self._tarjeta(marco, padx=4, pady=4)
        lista_caja.pack(fill="both", expand=True, pady=(8, 0))
        self.lista = tk.Listbox(
            lista_caja, height=6, bg=CAMPO, fg=TEXTO, selectbackground=ACENTO, selectforeground="#041018",
            highlightthickness=0, relief="flat", font=(FUENTE, 10), activestyle="none",
        )
        self.lista.pack(fill="both", expand=True)

        botones = tk.Frame(marco, bg=FONDO)
        botones.pack(fill="x", pady=(12, 0))
        self._boton(botones, "Elegir .osr", self.elegir).pack(side="left")
        self._boton(botones, "Quitar", self.quitar).pack(side="left", padx=(8, 0))
        self.boton_cancelar = self._boton(botones, "Cancelar", self.cancelar, peligro=True)
        self.boton_cancelar.pack(side="right")
        self.boton_cancelar.configure(state="disabled")
        self._boton(botones, "Renderizar", lambda: self.lanzar(False), acento=True).pack(side="right", padx=(0, 8))
        self._boton(botones, "Vista previa", lambda: self.lanzar(True)).pack(side="right", padx=(0, 8))

        progreso = tk.Frame(marco, bg=FONDO)
        progreso.pack(fill="x", pady=(14, 0))
        self.estado = tk.StringVar(value="Listo para renderizar.")
        tk.Label(progreso, textvariable=self.estado, bg=FONDO, fg=SUAVE, font=(FUENTE, 9)).pack(anchor="w")
        self.barra = ttk.Progressbar(progreso, maximum=100, mode="determinate")
        self.barra.pack(fill="x", pady=(6, 0))

        tk.Label(marco, text="Cola", bg=FONDO, fg=TEXTO, font=(FUENTE, 12, "bold")).pack(anchor="w", pady=(14, 4))
        cola_caja = self._tarjeta(marco, padx=4, pady=4)
        cola_caja.pack(fill="both", expand=True)
        self.cola = tk.Listbox(
            cola_caja, height=5, bg=CAMPO, fg=TEXTO, selectbackground=ACENTO, selectforeground="#041018",
            highlightthickness=0, relief="flat", font=(FUENTE, 10), activestyle="none",
        )
        self.cola.pack(fill="both", expand=True)

    def _armar_config(self, marco):
        pie = tk.Frame(marco, bg=FONDO)
        pie.pack(side="bottom", fill="x", pady=(12, 0))
        casillas = tk.Frame(pie, bg=FONDO)
        casillas.pack(fill="x", pady=(0, 10))
        self.outro = tk.BooleanVar(value=bool(self.cfg.get("outro", True)))
        self.congelar = tk.BooleanVar(value=bool(self.cfg.get("congelar_inicio")))
        self.exportar_cfg = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        for texto, var in (
            ("Añadir outro", self.outro),
            ("Congelar el inicio", self.congelar),
            ("Exportar intro y outro sueltas", self.exportar_cfg),
        ):
            tk.Checkbutton(
                casillas, text=texto, variable=var, bg=FONDO, fg=TEXTO, selectcolor=PANEL,
                activebackground=FONDO, activeforeground=TEXTO, font=(FUENTE, 9),
            ).pack(side="left", padx=(0, 14))
        self._boton(pie, "Guardar", self.guardar_config, acento=True).pack(side="left")
        self.estado_config = tk.StringVar(value="Los cambios se usan al guardar.")
        tk.Label(pie, textvariable=self.estado_config, bg=FONDO, fg=SUAVE, font=(FUENTE, 9)).pack(
            side="left", padx=(12, 0)
        )

        lienzo = tk.Canvas(marco, bg=FONDO, highlightthickness=0)
        barra = ttk.Scrollbar(marco, orient="vertical", command=lienzo.yview)
        lienzo.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        lienzo.pack(side="left", fill="both", expand=True)
        cuerpo = tk.Frame(lienzo, bg=FONDO)
        cuerpo_id = lienzo.create_window((0, 0), window=cuerpo, anchor="nw")

        def _ajustar(_evento=None):
            lienzo.configure(scrollregion=lienzo.bbox("all"))
            lienzo.itemconfigure(cuerpo_id, width=lienzo.winfo_width())

        cuerpo.bind("<Configure>", _ajustar)
        lienzo.bind("<Configure>", _ajustar)
        marco = cuerpo

        tk.Label(
            marco, text="Pega el client id y el client secret de tu aplicación OAuth de osu!.",
            bg=FONDO, fg=SUAVE, font=(FUENTE, 9),
        ).pack(anchor="w")

        claves = self._tarjeta(marco)
        claves.pack(fill="x", pady=(8, 0))
        self.client_id = tk.StringVar(value=str(self.cfg.get("client_id") or ""))
        self.client_secret = tk.StringVar(value=str(self.cfg.get("client_secret") or ""))
        self.mostrar_secret = tk.BooleanVar(value=False)
        fila_id = tk.Frame(claves, bg=PANEL)
        fila_id.pack(fill="x")
        tk.Label(fila_id, text="Client ID", bg=PANEL, fg=TEXTO, font=(FUENTE, 10, "bold"), width=14, anchor="w").pack(side="left")
        self.entrada_id = tk.Entry(
            fila_id, textvariable=self.client_id, bg=CAMPO, fg=TEXTO, insertbackground=ACENTO,
            relief="flat", font=(FUENTE, 11), highlightthickness=1, highlightbackground=ACENTO_OSCURO,
            highlightcolor=ACENTO,
        )
        self.entrada_id.pack(side="left", fill="x", expand=True, ipady=6)
        fila_secret = tk.Frame(claves, bg=PANEL)
        fila_secret.pack(fill="x", pady=(10, 0))
        tk.Label(fila_secret, text="Client Secret", bg=PANEL, fg=TEXTO, font=(FUENTE, 10, "bold"), width=14, anchor="w").pack(side="left")
        self.entrada_secret = tk.Entry(
            fila_secret, textvariable=self.client_secret, show="*", bg=CAMPO, fg=TEXTO, insertbackground=ACENTO,
            relief="flat", font=(FUENTE, 11), highlightthickness=1, highlightbackground=ACENTO_OSCURO,
            highlightcolor=ACENTO,
        )
        self.entrada_secret.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Checkbutton(
            claves, text="Mostrar el secret", variable=self.mostrar_secret, command=self._ver_secret,
            bg=PANEL, fg=TEXTO, selectcolor=CAMPO, activebackground=PANEL, activeforeground=TEXTO,
            font=(FUENTE, 9),
        ).pack(anchor="w", pady=(8, 0))

        resto = self._tarjeta(marco)
        resto.pack(fill="both", expand=True, pady=(12, 0))
        resto.columnconfigure(1, weight=1)
        self.danser_dir = tk.StringVar(value=str(self.cfg.get("danser_dir") or ""))
        self.perfil_danser = tk.StringVar(value=str(self.cfg.get("perfil_danser") or ""))
        self.carpeta_videos = tk.StringVar(value=str(self.cfg.get("carpeta_videos") or ""))
        self.carpeta_salida = tk.StringVar(value=str(self.cfg.get("carpeta_salida") or ""))
        self.plantilla_cfg = tk.StringVar(value=nombre_plantilla(self.cfg))
        modo = str(self.cfg.get("codificador") or "auto").strip().lower() or "auto"
        self.codificador = tk.StringVar(value=modo if modo in ("auto", "cpu") else "auto")
        self._fila_ruta(resto, 0, "Carpeta de danser", self.danser_dir, "Vacío = danser/ del proyecto")
        self._fila_texto(resto, 1, "Perfil de danser", self.perfil_danser, "Vacío = default")
        self._fila_ruta(resto, 2, "Videos de danser", self.carpeta_videos, "Vacío = carpeta videos de danser")
        self._fila_ruta(resto, 3, "Carpeta de salida", self.carpeta_salida, "Vacío = videos/ del proyecto")
        tk.Label(resto, text="Plantilla", bg=PANEL, fg=TEXTO, font=(FUENTE, 10)).grid(row=4, column=0, sticky="w", pady=(10, 0))
        self.combo_plantilla_cfg = ttk.Combobox(
            resto, textvariable=self.plantilla_cfg, values=self._plantillas(), state="readonly", width=22
        )
        self.combo_plantilla_cfg.grid(row=4, column=1, sticky="w", padx=(10, 0), pady=(10, 0))
        tk.Label(resto, text="Codificador", bg=PANEL, fg=TEXTO, font=(FUENTE, 10)).grid(row=5, column=0, sticky="w", pady=(10, 0))
        ttk.Combobox(
            resto, textvariable=self.codificador, values=("auto", "cpu"), state="readonly", width=22
        ).grid(row=5, column=1, sticky="w", padx=(10, 0), pady=(10, 0))

    def _plantillas(self):
        plantillas = listar_plantillas()
        actual = nombre_plantilla(self.cfg)
        if actual not in plantillas:
            plantillas = [actual] + plantillas
        return plantillas

    def _fila_texto(self, padre, fila, etiqueta, variable, ayuda):
        tk.Label(padre, text=etiqueta, bg=PANEL, fg=TEXTO, font=(FUENTE, 10)).grid(
            row=fila, column=0, sticky="w", pady=(10, 0)
        )
        tk.Entry(
            padre, textvariable=variable, bg=CAMPO, fg=TEXTO, insertbackground=ACENTO,
            relief="flat", font=(FUENTE, 10), highlightthickness=1, highlightbackground=ACENTO_OSCURO,
            highlightcolor=ACENTO,
        ).grid(row=fila, column=1, sticky="ew", padx=(10, 0), pady=(10, 0), ipady=4)
        padre.columnconfigure(1, weight=1)
        tk.Label(padre, text=ayuda, bg=PANEL, fg=SUAVE, font=(FUENTE, 8)).grid(
            row=fila, column=2, sticky="w", padx=(8, 0), pady=(10, 0)
        )

    def _fila_ruta(self, padre, fila, etiqueta, variable, ayuda):
        self._fila_texto(padre, fila, etiqueta, variable, ayuda)
        self._boton(padre, "Elegir", lambda v=variable: self._elegir_carpeta(v)).grid(
            row=fila, column=3, sticky="w", padx=(8, 0), pady=(10, 0)
        )

    def _elegir_carpeta(self, variable):
        ruta = filedialog.askdirectory(title="Elige una carpeta", initialdir=str(RAIZ))
        if ruta:
            variable.set(ruta)

    def _ver_secret(self):
        self.entrada_secret.configure(show="" if self.mostrar_secret.get() else "*")

    def guardar_config(self):
        try:
            self.cfg = guardar_configuracion({
                "client_id": self.client_id.get(),
                "client_secret": self.client_secret.get(),
                "danser_dir": self.danser_dir.get(),
                "perfil_danser": self.perfil_danser.get(),
                "carpeta_videos": self.carpeta_videos.get(),
                "carpeta_salida": self.carpeta_salida.get(),
                "plantilla": self.plantilla_cfg.get(),
                "codificador": self.codificador.get(),
                "outro": self.outro.get(),
                "congelar_inicio": self.congelar.get(),
                "exportar_intro_outro": self.exportar_cfg.get(),
            })
        except SystemExit as e:
            self.estado_config.set(str(e))
            messagebox.showerror("eldelas overlay", str(e))
            return
        self.plantilla.set(nombre_plantilla(self.cfg))
        self.exportar.set(bool(self.cfg.get("exportar_intro_outro")))
        self.estado_config.set("Configuración guardada.")

    def _sincronizar_config(self):
        self.cfg = cargar_config(permitir_falta=True)
        self.client_id.set(str(self.cfg.get("client_id") or ""))
        self.client_secret.set(str(self.cfg.get("client_secret") or ""))
        self.danser_dir.set(str(self.cfg.get("danser_dir") or ""))
        self.perfil_danser.set(str(self.cfg.get("perfil_danser") or ""))
        self.carpeta_videos.set(str(self.cfg.get("carpeta_videos") or ""))
        self.carpeta_salida.set(str(self.cfg.get("carpeta_salida") or ""))
        self.plantilla_cfg.set(nombre_plantilla(self.cfg))
        modo = str(self.cfg.get("codificador") or "auto").strip().lower() or "auto"
        self.codificador.set(modo if modo in ("auto", "cpu") else "auto")
        self.outro.set(bool(self.cfg.get("outro", True)))
        self.congelar.set(bool(self.cfg.get("congelar_inicio")))
        self.exportar_cfg.set(bool(self.cfg.get("exportar_intro_outro")))

    def _boton(self, padre, texto, comando, acento=False, peligro=False):
        if acento:
            fondo, hover, color = ACENTO, BRILLO, "#041018"
        elif peligro:
            fondo, hover, color = PELIGRO, "#ff7b87", TEXTO
        else:
            fondo, hover, color = PANEL_ALTO, "#1a3148", TEXTO
        boton = tk.Button(
            padre, text=texto, command=comando, bg=fondo, fg=color,
            activebackground=hover, activeforeground=color,
            relief="flat", padx=14, pady=6, font=(FUENTE, 10, "bold"), cursor="hand2",
            highlightthickness=1, highlightbackground=ACENTO if acento else ACENTO_OSCURO,
            disabledforeground="#6d7c8c",
        )

        def _entrar(_evento, b=boton, h=hover):
            if str(b["state"]) != "disabled":
                b.configure(bg=h)

        def _salir(_evento, b=boton, f=fondo):
            if str(b["state"]) != "disabled":
                b.configure(bg=f)

        boton.bind("<Enter>", _entrar)
        boton.bind("<Leave>", _salir)
        return boton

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
            actual = cargar_config(permitir_falta=True)
            if not str(actual.get("client_id") or "").strip() or not str(actual.get("client_secret") or "").strip():
                self.pestanas.select(self.tab_config)
                raise SystemExit("Falta client id o client secret. Pégalos en Configuración y pulsa Guardar.")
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
