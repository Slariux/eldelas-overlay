"""Ventana moderna con pestañas Render y Configuración."""
import ctypes
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from . import control
from .cli import RAIZ, cargar_config, carpeta_salida, guardar_configuracion, guardar_opciones, procesar_cola
from .danser import buscar_danser
from .osu_api import crear_sesion
from .overlay import listar_plantillas, nombre_plantilla

# Colores del icono: rosa, magenta, blanco y fondo oscuro.
FONDO = "#08060a"
PANEL = "#140c14"
PANEL_ALTO = "#2a1424"
CAMPO = "#0c080e"
TEXTO = "#ffffff"
SUAVE = "#f3c6d6"
ROSA = "#f84080"
ROSA_OSCURO = "#c02058"
MAGENTA = "#c02058"
MAGENTA_OSCURO = "#8a1840"
PELIGRO = "#ff5d6c"
HOVER = "#3a1c30"
FUENTE = "Segoe UI"
ICONO_PNG = RAIZ / "programa" / "recursos" / "icono.png"
ICONO_ICO = RAIZ / "programa" / "recursos" / "icono.ico"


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
    previos = getattr(widget, "_drop_callbacks", [])
    widget._drop_callbacks = list(previos) + guardados


class ListaNeon:
    """Lista redondeada: sustituye el Listbox clásico de Windows."""

    def __init__(self, padre, alto=140, seleccionable=False):
        self.seleccionable = seleccionable
        self.items = []
        self.seleccion = None
        self.marco = ctk.CTkScrollableFrame(
            padre, height=alto, fg_color=CAMPO, corner_radius=14,
            border_width=1, border_color=MAGENTA,
            scrollbar_button_color=MAGENTA, scrollbar_button_hover_color=ROSA,
        )
        self.vacio = ctk.CTkLabel(
            self.marco, text="Suelta aquí tus .osr, o elígelos.",
            text_color=SUAVE, font=(FUENTE, 12),
        )
        self._pintar()

    def pack(self, **kwargs):
        self.marco.pack(**kwargs)

    def insert(self, indice, texto):
        if indice == "end" or indice >= len(self.items):
            self.items.append(texto)
        else:
            self.items.insert(int(indice), texto)
        self._pintar()

    def delete(self, inicio, fin=None):
        if fin == "end":
            if inicio == 0:
                self.items = []
            else:
                self.items = self.items[:inicio]
        elif fin is None:
            del self.items[inicio]
        else:
            del self.items[inicio:fin + 1]
        if self.seleccion is not None and self.seleccion >= len(self.items):
            self.seleccion = None
        self._pintar()

    def curselection(self):
        if self.seleccion is None:
            return ()
        return (self.seleccion,)

    def _elegir(self, indice):
        if not self.seleccionable:
            return
        self.seleccion = indice
        self._pintar()

    def _pintar(self):
        for hijo in self.marco.winfo_children():
            hijo.destroy()
        if not self.items:
            self.vacio = ctk.CTkLabel(
                self.marco, text="Suelta aquí tus .osr, o elígelos." if self.seleccionable else "La cola aparece al renderizar.",
                text_color=SUAVE, font=(FUENTE, 12),
            )
            self.vacio.pack(anchor="w", padx=10, pady=10)
            return
        for i, texto in enumerate(self.items):
            activo = self.seleccionable and self.seleccion == i
            fila = ctk.CTkButton(
                self.marco, text=texto, anchor="w",
                fg_color=ROSA if activo else PANEL_ALTO,
                hover_color=ROSA_OSCURO if activo else HOVER,
                text_color="#1a0610" if activo else TEXTO,
                corner_radius=10, height=32, font=(FUENTE, 12),
                command=(lambda i=i: self._elegir(i)) if self.seleccionable else None,
            )
            fila.pack(fill="x", padx=6, pady=3)


class Ventana:
    def __init__(self):
        self.cfg = cargar_config(permitir_falta=True)
        _id_app_windows()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.raiz = ctk.CTk()
        self.raiz.title("eldelas overlay")
        self.raiz.geometry("980x920")
        self.raiz.minsize(860, 800)
        self.raiz.configure(fg_color=FONDO)
        self.replays = []
        self.ocupado = False
        self._poner_icono()

        marco = ctk.CTkFrame(self.raiz, fg_color=FONDO, corner_radius=0)
        marco.pack(fill="both", expand=True, padx=22, pady=18)

        cabecera = ctk.CTkFrame(marco, fg_color=FONDO, corner_radius=0)
        cabecera.pack(fill="x")
        if self._icono_ui is not None:
            ctk.CTkLabel(cabecera, text="", image=self._icono_ui).pack(side="left", padx=(0, 12))
        textos = ctk.CTkFrame(cabecera, fg_color=FONDO, corner_radius=0)
        textos.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            textos, text="eldelas overlay", text_color=ROSA,
            font=(FUENTE, 26, "bold"), anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            textos, text="Renderiza el replay o guarda la configuración. Los videos quedan en videos/.",
            text_color=SUAVE, font=(FUENTE, 13), anchor="w",
        ).pack(anchor="w", pady=(2, 0))
        ctk.CTkFrame(marco, fg_color=ROSA, height=3, corner_radius=2).pack(fill="x", pady=(12, 14))

        self.pestanas = ctk.CTkTabview(
            marco, fg_color=PANEL, corner_radius=18,
            border_width=1, border_color=MAGENTA,
            segmented_button_fg_color=PANEL_ALTO,
            segmented_button_selected_color=ROSA,
            segmented_button_selected_hover_color=ROSA_OSCURO,
            segmented_button_unselected_color=PANEL_ALTO,
            segmented_button_unselected_hover_color=HOVER,
            text_color=TEXTO,
            segmented_button_font=(FUENTE, 13, "bold"),
        )
        self.pestanas.pack(fill="both", expand=True)
        self.pestanas.add("Render")
        self.pestanas.add("Configuración")
        self.tab_render = self.pestanas.tab("Render")
        self.tab_config = self.pestanas.tab("Configuración")
        self._armar_render(self.tab_render)
        self._armar_config(self.tab_config)
        self.pestanas.configure(command=self._reenganchar_arrastre)

        self.raiz.after(250, lambda: _activar_arrastre(self.raiz, self.agregar))

    def _reenganchar_arrastre(self):
        self.raiz.after(80, lambda: _activar_arrastre(self.raiz, self.agregar))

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
                imagen = Image.open(ICONO_PNG)
                self._icono_ui = ctk.CTkImage(light_image=imagen, dark_image=imagen, size=(64, 64))
            except (tk.TclError, OSError):
                self._icono_ventana = None
                self._icono_ui = None

    def _tarjeta(self, padre):
        return ctk.CTkFrame(
            padre, fg_color=PANEL, corner_radius=16,
            border_width=1, border_color=MAGENTA,
        )

    def _armar_render(self, marco):
        opciones = self._tarjeta(marco)
        opciones.pack(fill="x", padx=4, pady=(4, 0))
        fila = ctk.CTkFrame(opciones, fg_color=PANEL, corner_radius=0)
        fila.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(fila, text="PLANTILLA", text_color=SUAVE, font=(FUENTE, 11, "bold")).pack(side="left")
        plantillas = self._plantillas()
        self.plantilla = tk.StringVar(value=nombre_plantilla(self.cfg))
        self.combo_plantilla = ctk.CTkComboBox(
            fila, variable=self.plantilla, values=plantillas, state="readonly", width=180,
            fg_color=CAMPO, border_color=MAGENTA, button_color=MAGENTA,
            button_hover_color=ROSA, dropdown_fg_color=PANEL, dropdown_hover_color=PANEL_ALTO,
            text_color=TEXTO, corner_radius=10, font=(FUENTE, 13),
        )
        self.combo_plantilla.pack(side="left", padx=(10, 0))
        self.exportar = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        ctk.CTkCheckBox(
            opciones, text="Exportar intro y outro sueltas", variable=self.exportar,
            fg_color=ROSA, hover_color=ROSA_OSCURO, border_color=ROSA,
            checkmark_color="#1a0610", text_color=TEXTO, font=(FUENTE, 13),
        ).pack(anchor="w", padx=14, pady=(4, 12))

        ctk.CTkLabel(marco, text="Replays", text_color=TEXTO, font=(FUENTE, 16, "bold"), anchor="w").pack(
            anchor="w", padx=6, pady=(14, 0)
        )
        ctk.CTkLabel(
            marco, text="Arrastra uno o varios .osr aquí, o elígelos.",
            text_color=SUAVE, font=(FUENTE, 12), anchor="w",
        ).pack(anchor="w", padx=6)
        self.lista = ListaNeon(marco, alto=132, seleccionable=True)
        self.lista.pack(fill="both", expand=True, padx=4, pady=(8, 0))

        acciones = self._tarjeta(marco)
        acciones.pack(fill="x", padx=4, pady=(12, 0))
        botones = ctk.CTkFrame(acciones, fg_color=PANEL, corner_radius=0)
        botones.pack(fill="x", padx=12, pady=10)
        self._boton(botones, "Elegir .osr", self.elegir).pack(side="left")
        self._boton(botones, "Quitar", self.quitar).pack(side="left", padx=(8, 0))
        self.boton_cancelar = self._boton(botones, "Cancelar", self.cancelar, peligro=True)
        self.boton_cancelar.pack(side="right")
        self.boton_cancelar.configure(state="disabled")
        self._boton(botones, "Renderizar", lambda: self.lanzar(False), acento=True).pack(side="right", padx=(0, 8))
        self._boton(botones, "Vista previa", lambda: self.lanzar(True)).pack(side="right", padx=(0, 8))

        progreso = self._tarjeta(marco)
        progreso.pack(fill="x", padx=4, pady=(12, 0))
        interior = ctk.CTkFrame(progreso, fg_color=PANEL, corner_radius=0)
        interior.pack(fill="x", padx=14, pady=(10, 12))
        self.estado = tk.StringVar(value="Listo para renderizar.")
        ctk.CTkLabel(
            interior, textvariable=self.estado, text_color=SUAVE, font=(FUENTE, 12),
            anchor="w", fg_color=PANEL,
        ).pack(anchor="w")
        self.barra = ctk.CTkProgressBar(
            interior, height=14, corner_radius=8, fg_color=CAMPO, progress_color=ROSA,
            border_width=1, border_color=MAGENTA, bg_color=PANEL,
        )
        self.barra.pack(fill="x", pady=(8, 0))
        self.barra.set(0)

        ctk.CTkLabel(marco, text="Cola", text_color=TEXTO, font=(FUENTE, 16, "bold"), anchor="w").pack(
            anchor="w", padx=6, pady=(14, 4)
        )
        self.cola = ListaNeon(marco, alto=110, seleccionable=False)
        self.cola.pack(fill="x", padx=4, pady=(0, 4))

    def _armar_config(self, marco):
        pie = self._tarjeta(marco)
        pie.pack(side="bottom", fill="x", padx=4, pady=(12, 4))
        casillas = ctk.CTkFrame(pie, fg_color=PANEL, corner_radius=0)
        casillas.pack(fill="x", padx=12, pady=(10, 8))
        self.outro = tk.BooleanVar(value=bool(self.cfg.get("outro", True)))
        self.congelar = tk.BooleanVar(value=bool(self.cfg.get("congelar_inicio")))
        self.exportar_cfg = tk.BooleanVar(value=bool(self.cfg.get("exportar_intro_outro")))
        for texto, var in (
            ("Añadir outro", self.outro),
            ("Congelar el inicio", self.congelar),
            ("Exportar intro y outro sueltas", self.exportar_cfg),
        ):
            ctk.CTkCheckBox(
                casillas, text=texto, variable=var,
                fg_color=ROSA, hover_color=ROSA_OSCURO, border_color=ROSA,
                checkmark_color="#1a0610", text_color=TEXTO, font=(FUENTE, 12),
                bg_color=PANEL,
            ).pack(side="left", padx=(0, 14))
        acciones = ctk.CTkFrame(pie, fg_color=PANEL, corner_radius=0)
        acciones.pack(fill="x", padx=12, pady=(0, 10))
        self._boton(acciones, "Guardar", self.guardar_config, acento=True).pack(side="left")
        self.estado_config = tk.StringVar(value="Los cambios se usan al guardar.")
        ctk.CTkLabel(
            acciones, textvariable=self.estado_config, text_color=SUAVE, font=(FUENTE, 12),
            fg_color=PANEL,
        ).pack(side="left", padx=(12, 0))

        cuerpo = ctk.CTkScrollableFrame(
            marco, fg_color=PANEL, corner_radius=0,
            scrollbar_button_color=MAGENTA, scrollbar_button_hover_color=ROSA,
        )
        cuerpo.pack(fill="both", expand=True)

        ctk.CTkLabel(
            cuerpo, text="Pega el client id y el client secret de tu aplicación OAuth de osu!.",
            text_color=SUAVE, font=(FUENTE, 12), anchor="w",
        ).pack(anchor="w", padx=4)

        claves = self._tarjeta(cuerpo)
        claves.pack(fill="x", pady=(8, 0), padx=4)
        self.client_id = tk.StringVar(value=str(self.cfg.get("client_id") or ""))
        self.client_secret = tk.StringVar(value=str(self.cfg.get("client_secret") or ""))
        self.mostrar_secret = tk.BooleanVar(value=False)
        fila_id = ctk.CTkFrame(claves, fg_color=PANEL, corner_radius=0)
        fila_id.pack(fill="x", padx=14, pady=(12, 0))
        ctk.CTkLabel(fila_id, text="Client ID", text_color=TEXTO, font=(FUENTE, 13, "bold"), width=120, anchor="w").pack(side="left")
        self.entrada_id = ctk.CTkEntry(
            fila_id, textvariable=self.client_id, fg_color=CAMPO, border_color=MAGENTA,
            text_color=TEXTO, corner_radius=10, height=36, font=(FUENTE, 13),
        )
        self.entrada_id.pack(side="left", fill="x", expand=True)
        fila_secret = ctk.CTkFrame(claves, fg_color=PANEL, corner_radius=0)
        fila_secret.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(fila_secret, text="Client Secret", text_color=TEXTO, font=(FUENTE, 13, "bold"), width=120, anchor="w").pack(side="left")
        self.entrada_secret = ctk.CTkEntry(
            fila_secret, textvariable=self.client_secret, show="*", fg_color=CAMPO, border_color=MAGENTA,
            text_color=TEXTO, corner_radius=10, height=36, font=(FUENTE, 13),
        )
        self.entrada_secret.pack(side="left", fill="x", expand=True)
        ctk.CTkCheckBox(
            claves, text="Mostrar el secret", variable=self.mostrar_secret, command=self._ver_secret,
            fg_color=ROSA, hover_color=ROSA_OSCURO, border_color=ROSA,
            checkmark_color="#1a0610", text_color=TEXTO, font=(FUENTE, 12),
        ).pack(anchor="w", padx=14, pady=(8, 12))

        resto = self._tarjeta(cuerpo)
        resto.pack(fill="x", pady=(12, 8), padx=4)
        self.danser_dir = tk.StringVar(value=str(self.cfg.get("danser_dir") or ""))
        self.perfil_danser = tk.StringVar(value=str(self.cfg.get("perfil_danser") or ""))
        self.carpeta_videos = tk.StringVar(value=str(self.cfg.get("carpeta_videos") or ""))
        self.carpeta_salida = tk.StringVar(value=str(self.cfg.get("carpeta_salida") or ""))
        self.plantilla_cfg = tk.StringVar(value=nombre_plantilla(self.cfg))
        modo = str(self.cfg.get("codificador") or "auto").strip().lower() or "auto"
        self.codificador = tk.StringVar(value=modo if modo in ("auto", "cpu") else "auto")
        self._fila_ruta(resto, "Carpeta de danser", self.danser_dir, "Vacío = danser/ del proyecto")
        self._fila_texto(resto, "Perfil de danser", self.perfil_danser, "Vacío = default")
        self._fila_ruta(resto, "Videos de danser", self.carpeta_videos, "Vacío = carpeta videos de danser")
        self._fila_ruta(resto, "Carpeta de salida", self.carpeta_salida, "Vacío = videos/ del proyecto")
        self._fila_combo(resto, "Plantilla", self.plantilla_cfg, self._plantillas())
        self._fila_combo(resto, "Codificador", self.codificador, ("auto", "cpu"))

    def _plantillas(self):
        plantillas = listar_plantillas()
        actual = nombre_plantilla(self.cfg)
        if actual not in plantillas:
            plantillas = [actual] + plantillas
        return plantillas

    def _fila_texto(self, padre, etiqueta, variable, ayuda):
        fila = ctk.CTkFrame(padre, fg_color=PANEL, corner_radius=0)
        fila.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(fila, text=etiqueta, text_color=TEXTO, font=(FUENTE, 13), width=140, anchor="w").pack(side="left")
        ctk.CTkEntry(
            fila, textvariable=variable, fg_color=CAMPO, border_color=MAGENTA,
            text_color=TEXTO, corner_radius=10, height=34, font=(FUENTE, 12),
        ).pack(side="left", fill="x", expand=True, padx=(8, 8))
        ctk.CTkLabel(fila, text=ayuda, text_color=SUAVE, font=(FUENTE, 11)).pack(side="left")
        return fila

    def _fila_ruta(self, padre, etiqueta, variable, ayuda):
        fila = self._fila_texto(padre, etiqueta, variable, ayuda)
        self._boton(fila, "Elegir", lambda v=variable: self._elegir_carpeta(v)).pack(side="left", padx=(8, 0))

    def _fila_combo(self, padre, etiqueta, variable, valores):
        fila = ctk.CTkFrame(padre, fg_color=PANEL, corner_radius=0)
        fila.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(fila, text=etiqueta, text_color=TEXTO, font=(FUENTE, 13), width=140, anchor="w").pack(side="left")
        ctk.CTkComboBox(
            fila, variable=variable, values=list(valores), state="readonly", width=180,
            fg_color=CAMPO, border_color=MAGENTA, button_color=MAGENTA,
            button_hover_color=ROSA, dropdown_fg_color=PANEL, dropdown_hover_color=PANEL_ALTO,
            text_color=TEXTO, corner_radius=10, font=(FUENTE, 13),
        ).pack(side="left", padx=(8, 0))
        if etiqueta == "Codificador":
            fila.pack_configure(pady=(10, 14))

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

    def _boton(self, padre, texto, comando, acento=False, peligro=False):
        if acento:
            fondo, hover, color = ROSA, ROSA_OSCURO, "#1a0610"
        elif peligro:
            fondo, hover, color = PELIGRO, "#ff7b87", TEXTO
        else:
            fondo, hover, color = PANEL_ALTO, HOVER, TEXTO
        return ctk.CTkButton(
            padre, text=texto, command=comando, fg_color=fondo, hover_color=hover,
            text_color=color, corner_radius=12, height=36, font=(FUENTE, 13, "bold"),
            border_width=1, border_color=ROSA if acento else MAGENTA,
            bg_color=PANEL,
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
        self.raiz.after(50, lambda: _activar_arrastre(self.raiz, self.agregar))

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
                self.pestanas.set("Configuración")
                raise SystemExit("Falta client id o client secret. Pégalos en Configuración y pulsa Guardar.")
            self.cfg = guardar_opciones(self.plantilla.get(), self.exportar.get())
        except SystemExit as e:
            messagebox.showerror("eldelas overlay", str(e))
            return
        self.ocupado = True
        self.boton_cancelar.configure(state="normal")
        self.barra.set(0)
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
        self.barra.set(max(0, min(1, valor)))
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
            hubo_exito = False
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
                    hubo_exito = True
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
            if hubo_exito and not vista_previa:
                self.raiz.after(0, lambda cfg=dict(cfg): self._abrir_salida(cfg))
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

    def _abrir_salida(self, cfg):
        """Abre la carpeta padre de los videos cuando la cola termina con algún render bien."""
        try:
            carpeta = carpeta_salida(cfg)
            carpeta.mkdir(parents=True, exist_ok=True)
            os.startfile(carpeta)
        except OSError:
            pass

    def _libre(self):
        self.ocupado = False
        self.boton_cancelar.configure(state="disabled")

    def correr(self):
        self.raiz.mainloop()


def abrir_ventana():
    Ventana().correr()
