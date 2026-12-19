"""Panel de escritorio de Keybow Desk (Tkinter, sin dependencias extra)."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
import tkinter.colorchooser as colorchooser
from tkinter import messagebox, simpledialog, ttk

from . import config as cfg
from .integrations import (Gmail, LGMonitor, OpenCode, PRReview, Spotify,
                           Teams, VSCode)
from .protocol import KeybowLink

BG = "#14171d"
BG2 = "#1b1f27"
BG3 = "#232833"
FG = "#e6e9ef"
FG_DIM = "#8b93a7"
ACCENT = "#4dabf7"
OK = "#2f9e6e"
WARN = "#f5a623"
ERR = "#e03131"

LEVEL_COLOR = {"ok": OK, "warn": WARN, "error": ERR, "busy": ACCENT,
               "off": FG_DIM}

# Etiqueta corta que se dibuja sobre cada tecla (máx. 7 caracteres)
KEY_SHORT = {
    "project1": "P1", "project2": "P2", "project3": "P3", "project4": "P4",
    "project5": "P5", "project6": "P6", "project7": "P7", "project8": "P8",
    "gmail": "Gmail", "teams": "Teams", "spotify": "Spotify",
    "lg": "LG", "pr": "PR", "vsc": "VS Code", "vscmove": "Mover",
    "off": "Apagar",
}


def on_color(rgb):
    lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    return "#000000" if lum > 140 else "#ffffff"


class KeybowDesk(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Keybow Desk · configurador 4×4")
        self.configure(bg=BG)
        self.geometry("1000x780")
        self.minsize(900, 700)
        self._set_icon()

        self.conf = cfg.load()
        self.secrets = cfg.load_secrets()
        self.queue = queue.Queue()
        self.drive = cfg.find_circuitpy_drive()

        self.key_widgets = {}
        self.key_colors = {}
        self.key_modes = {}
        self._blink_jobs = {}
        self._status_vars = {}
        self._level_labels = {}
        self._slot_vars = {}
        self._project_names = {"(automático)": ""}
        self._lg_monitor_labels = {}
        self._calib = None
        self._tip = None
        self.log_lines = []
        self.integrations = {}

        self._build_ui()
        self._apply_config_to_widgets()

        self.link = KeybowLink(self._on_device_line, self._on_link_status,
                               self._log_ui)
        self.link.start()

        self.integrations["opencode"] = OpenCode(self, self.conf["opencode"])
        self.integrations["gmail"] = Gmail(
            self, self.conf["gmail"],
            lambda: self.secrets.get("gmail_password", ""))
        self.integrations["teams"] = Teams(self, self.conf["teams"])
        self.integrations["spotify"] = Spotify(self, self.conf["spotify"])
        self.integrations["lg"] = LGMonitor(self, self.conf["lg"])
        self.integrations["pr"] = PRReview(self, self.conf["pr"])
        self.integrations["vsc"] = VSCode(self, self.conf["vsc"])

        for name, integ in self.integrations.items():
            var = getattr(self, "var_en_" + name, None)
            if var is not None:
                integ.set_enabled(bool(var.get()))

        self.after(80, self._pump)
        self.after(400, self._initial_push)
        self.after(900, self._lg_refresh_monitors)
        self.after(6000, self._resync_loop)
        self._resync_busy = False
        self._resync_at = 0.0
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ==================================================================== UI
    def _set_icon(self):
        """Icono de la ventana: barra de tareas, Alt+Tab y barra de título.

        Sin esto Windows muestra la pluma de Tk (icono por defecto feo).
        Se usa el PNG a 256 px para que salga nítido; si no existe, se
        cae al .ico. La referencia se guarda en `self._icon_img`: si no,
        Tk la recolecta y el icono desaparece.
        """
        try:
            png = cfg.LOGO_PATH
            if png.is_file():
                self._icon_img = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_img)
                return
        except Exception:
            pass
        try:
            ico = cfg.ICON_PATH
            if ico.is_file():
                self.iconbitmap(str(ico))
        except Exception:
            pass

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=BG2)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Dim.TLabel", background=BG, foreground=FG_DIM)
        style.configure("Card.TLabel", background=BG2, foreground=FG)
        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.configure("Card.TCheckbutton", background=BG2, foreground=FG)
        style.configure("TButton", background=BG3, foreground=FG)
        style.configure("TEntry", fieldbackground=BG3, foreground=FG,
                        insertcolor=FG)
        # ComboBox oscuro: fondo de la app y letra blanca (tanto el campo
        # como la lista desplegable y su barra)
        style.configure("TCombobox", background=BG3, foreground=FG,
                        fieldbackground=BG3, arrowcolor=FG,
                        bordercolor=BG3, lightcolor=BG3, darkcolor=BG3,
                        padding=3)
        style.map("TCombobox",
                  fieldbackground=[("readonly", BG3)],
                  foreground=[("readonly", FG)],
                  selectbackground=[("readonly", ACCENT)],
                  selectforeground=[("readonly", "#000000")],
                  background=[("readonly", BG3), ("active", BG3)])
        style.configure("TCombobox.Listbox", background=BG2, foreground=FG,
                        fieldbackground=BG2, selectbackground=ACCENT,
                        selectforeground="#000000", borderwidth=0)
        style.map("TCombobox.Listbox",
                  background=[("selected", ACCENT)],
                  foreground=[("selected", "#000000")])
        style.configure("Vertical.TScrollbar", background="#2979FF",
                        troughcolor="#000000", bordercolor="#000000",
                        arrowcolor="#2979FF", relief="flat")
        style.map("Vertical.TScrollbar",
                  background=[("active", "#448AFF"), ("pressed", "#1565C0")])
        # la barra del desplegable usa el estilo base, no el vertical
        style.configure("TScrollbar", background="#2979FF",
                        troughcolor="#000000", bordercolor="#000000",
                        arrowcolor="#2979FF", relief="flat")
        style.map("TScrollbar",
                  background=[("active", "#448AFF"), ("pressed", "#1565C0")])
        style.map("TButton", background=[("active", ACCENT)])

        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(top, text="KEYBOW DESK", bg=BG, fg=FG,
                 font=("Segoe UI", 15, "bold")).pack(side="left")
        tk.Label(top, text="Pimoroni Keybow 2040 · Venus Dust 4×4 MX",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 9)).pack(
            side="left", padx=(10, 0), pady=(5, 0))
        self.var_link = tk.StringVar(value="● buscando Keybow…")
        self.lbl_link = tk.Label(top, textvariable=self.var_link, bg=BG, fg=WARN,
                                 font=("Segoe UI", 10, "bold"))
        self.lbl_link.pack(side="right")

        # Zona con scroll: si la ventana no está maximizada, la rueda del
        # ratón baja por las integraciones (el registro queda fijo abajo).
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=14, pady=(6, 0))

        self.canvas = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
        # Fondo negro + pulgar azul
        vsb = tk.Scrollbar(outer, orient="vertical", command=self.canvas.yview,
                           troughcolor="#000000", bg="#2979FF",
                           activebackground="#448AFF",
                           highlightthickness=0, borderwidth=0,
                           relief="flat", width=14)
        vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=vsb.set)

        body = tk.Frame(self.canvas, bg=BG)
        self._canvas_win = self.canvas.create_window((0, 0), window=body,
                                                     anchor="nw")
        body.bind("<Configure>",
                  lambda _e: self.canvas.configure(
                      scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.bind_all("<MouseWheel>", self._on_mousewheel)

        # ------------------------- teclado ---------------------------
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=False, padx=(0, 14))
        tk.Label(left, text="TECLADO", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")

        gridf = tk.Frame(left, bg=BG)
        gridf.pack(pady=(8, 6))
        for r, row in enumerate(cfg.ROWS_TOP_DOWN):
            for c, kn in enumerate(row):
                b = tk.Button(gridf, text="", width=7, height=3, relief="flat",
                              bd=0, highlightthickness=0, cursor="hand2",
                              font=("Segoe UI", 9, "bold"),
                              command=lambda n=kn: self._edit_key(n))
                b.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")
                b.bind("<Enter>", lambda _e, n=kn: self._show_key_tip(n))
                b.bind("<Leave>", lambda _e: self._hide_key_tip())
                self.key_widgets[kn] = b
                self.key_colors[kn] = (0, 0, 0)
                self.key_modes[kn] = "solid"

        tk.Label(left, text="clic en una tecla para editarla · el cable USB "
                            "queda en la fila de arriba", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 8)).pack(anchor="w")

        rowb = tk.Frame(left, bg=BG)
        rowb.pack(fill="x", pady=(14, 0))
        tk.Label(rowb, text="Brillo global", bg=BG, fg=FG).pack(side="left")
        self.var_bright = tk.IntVar(
            value=int(self.conf.get("brightness", 70)))
        tk.Scale(rowb, from_=0, to=100, orient="horizontal", showvalue=True,
                 bg="#2979FF", fg=FG, highlightthickness=0,
                 troughcolor="#000000", activebackground="#448AFF",
                 borderwidth=0, sliderrelief="flat", sliderlength=18,
                 length=190, variable=self.var_bright,
                 command=lambda _v: self._brightness_changed()
                 ).pack(side="left", padx=8)

        rowc = tk.Frame(left, bg=BG)
        rowc.pack(fill="x", pady=(12, 0))
        self._btn(rowc, "Guardar", self._save).pack(side="left", padx=(0, 6))
        self._btn(rowc, "Apagar todo", self._all_off).pack(side="left", padx=6)
        self._btn(rowc, "Encender todo", self._all_on).pack(side="left", padx=6)

        rowd = tk.Frame(left, bg=BG)
        rowd.pack(fill="x", pady=(6, 0))
        self._btn(rowd, "Reiniciar Keybow", self._reboot).pack(side="left")
        self._btn(rowd, "Abrir todo en VS Code", self._vsc_open).pack(
            side="left", padx=6)
        rowe = tk.Frame(left, bg=BG)
        rowe.pack(fill="x", pady=(6, 0))
        self._btn(rowe, "Sincronizar teclado", self._sync_keys).pack(
            side="left")
        self._btn(rowe, "Comprobar LED", self._check_leds).pack(
            side="left", padx=6)

        hint = tk.Frame(left, bg=BG2)
        hint.pack(fill="x", pady=(14, 0))
        tk.Label(hint, bg=BG2, fg=FG_DIM, justify="left", font=("Segoe UI", 8),
                 wraplength=330, text=(
                     "Fila 1 (arriba): libre · VS Code · LG · libre.\n"
                     "Fila 2: Gmail · Teams · Spotify · PR pendiente.\n"
                     "Filas 3-4 (abajo): 8 proyectos — P1..P4 en la última.\n"
                     "El cable USB queda en la fila de arriba.\n"
                     "Todo va a brillo máximo: los LED no se atenúan.\n"
                     "Rueda del ratón para bajar las integraciones.\n"
                     "Guardar escribe keymap.json en %s"
                     % (self.drive or "(unidad no encontrada)")
                 )).pack(padx=8, pady=8, anchor="w")

        # --------------------- integraciones -------------------------
        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="both", expand=True)
        tk.Label(right, text="INTEGRACIONES", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")

        oc = self._card(right, "OpenCode · un LED por proyecto", "opencode")
        self._enable_var("opencode", oc)
        er = tk.Frame(oc, bg=BG2)
        er.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(er, text="URL", bg=BG2, fg=FG_DIM, width=5,
                 anchor="w").pack(side="left")
        self.var_oc_url = tk.StringVar(
            value=self.conf["opencode"].get("url", ""))
        ttk.Entry(er, textvariable=self.var_oc_url, width=24).pack(
            side="left", padx=(0, 6))
        self._btn(er, "Descubrir", self._oc_discover).pack(side="left")

        self.slot_widgets = []
        colors = self.conf.get("colors", {})
        for i in range(8):
            rr = tk.Frame(oc, bg=BG2)
            rr.pack(fill="x", padx=10, pady=1)
            slot = "project%d" % (i + 1)
            # tecla física a la que corresponde esta fila (P1..P8)
            tk.Label(rr, text=KEY_SHORT.get(slot, slot), bg=BG2, fg=FG_DIM,
                     width=3, anchor="w",
                     font=("Segoe UI", 9, "bold")).pack(side="left",
                                                        padx=(0, 6))
            var = tk.StringVar(value="(automático)")
            self._slot_vars[slot] = var
            sw = tk.Button(rr, width=3, relief="flat", bd=0, cursor="hand2",
                           command=lambda s=slot: self._pick_slot_color(s))
            sw.configure(bg=colors.get(slot, "#444444"))
            sw.pack(side="left", padx=(0, 6))
            cb = ttk.Combobox(rr, textvariable=var, width=32, state="readonly",
                              values=["(automático)"])
            cb.pack(side="left", padx=(0, 6))
            cb.bind("<<ComboboxSelected>>",
                    lambda _e, s=slot: self._slot_changed(s))
            self._style_combo(cb)
            sv = tk.StringVar(value="—")
            self._status_vars["slot%d" % (i + 1)] = sv
            # sin width fijo: "trabajando… · MantiJudicial" son 27
            # caracteres y con width=20 se cortaba por la mitad
            lab = tk.Label(rr, textvariable=sv, bg=BG2, fg=FG_DIM,
                           anchor="w", font=("Segoe UI", 9))
            lab.pack(side="left", padx=(8, 0))
            self._level_labels["slot%d" % (i + 1)] = lab
            self.slot_widgets.append((slot, sw, cb))

        fr = tk.Frame(oc, bg=BG2)
        fr.pack(fill="x", padx=10, pady=(4, 10))
        tk.Label(oc, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=(
                     "«(automático)» = el panel elige solo el proyecto con "
                     "sesión activa; el rótulo de la derecha dice cuál.\n"
                     "LED: apagado = nada pendiente o aún ejecutándose · "
                     "parpadeo = TERMINADO (o esperándote).")
                 ).pack(padx=10, pady=(0, 4), fill="x")
        self._btn(fr, "Limpiar «terminado»", self._oc_clear).pack(side="left")
        # «Recargar» además abre en VS Code los proyectos de la lista de
        # ARRIBO (filas P1..P8) si no estaban abiertos; «Descubrir»
        # (arriba) solo refresca el servidor
        self._btn(fr, "Recargar proyectos",
                  lambda: self._oc_discover(True)).pack(
            side="left", padx=8)

        # informativo, en pequeño: cerrar la ventana solo desengancha el
        # TUI (la sesión sigue viva en el servicio), así que aquí queda
        # el comando de verdad para matarla
        tk.Label(oc, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8),
                 justify="left", anchor="w", text=(
                     "Matar una sesión:  opencode session delete <ID>   "
                     "(lista: opencode session list)\n"
                     "Parar el servicio:  opencode service stop   ·   "
                     "Cerrar la ventana solo desengancha el TUI, no "
                     "borra la sesión.")
                 ).pack(padx=10, pady=(0, 8), fill="x")

        g = self._card(right, "Gmail · correo nuevo", "gmail")
        self._enable_var("gmail", g)
        gr = tk.Frame(g, bg=BG2)
        gr.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(gr, text="Cuenta", bg=BG2, fg=FG_DIM, width=7,
                 anchor="w").pack(side="left")
        self.var_gmail_user = tk.StringVar(
            value=self.conf["gmail"].get("user", ""))
        ttk.Entry(gr, textvariable=self.var_gmail_user, width=28).pack(
            side="left", padx=(0, 6))
        self._btn(gr, "Contraseña de aplicación…",
                  self._gmail_password).pack(side="left")
        tk.Label(g, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=("Consíguela en myaccount.google.com/"
                                   "apppasswords (requiere 2 verificación)."
                                   "\nSe guarda solo en este equipo.")).pack(
            padx=10, pady=(0, 8), fill="x")

        t = self._card(right, "Microsoft Teams · alguien te escribe",
                       "teams")
        self._enable_var("teams", t)
        tr = tk.Frame(t, bg=BG2)
        tr.pack(fill="x", padx=10, pady=(0, 4))
        self._btn(tr, "Abrir ajustes de notificaciones",
                  self._open_notify_settings).pack(side="left")
        tk.Label(t, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=("Hay que dar permiso una vez: Ajustes → "
                                   "Privacidad y seguridad → Notificaciones → "
                                   "permitir a python.exe.")).pack(
            padx=10, pady=(0, 8), fill="x")

        sp = self._card(right, "Spotify · música", "spotify")
        self._enable_var("spotify", sp)
        spr = tk.Frame(sp, bg=BG2)
        spr.pack(fill="x", padx=10, pady=(0, 10))
        self._btn(spr, "Abrir Spotify", self._spotify_launch).pack(side="left")
        self._btn(spr, "Probar play/pause", self._spotify_toggle).pack(
            side="left", padx=8)
        vt = tk.Frame(sp, bg=BG2)
        vt.pack(fill="x", padx=10, pady=(0, 10))
        self._btn(vt, "Probar LED (verde/azul/rojo/blanco)",
                  self._led_test).pack(side="left")

        lg = self._card(right, "Pantalla LG · Gamer 1 / Gamer 2 / Vivid",
                        "lg")
        self._enable_var("lg", lg)
        mr = tk.Frame(lg, bg=BG2)
        mr.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(mr, text="Pantalla", bg=BG2, fg=FG_DIM, width=8,
                 anchor="w").pack(side="left")
        self.var_lg_monitor = tk.StringVar(
            value=self.conf["lg"].get("match", ""))
        self.cmb_lg_monitor = ttk.Combobox(mr, textvariable=self.var_lg_monitor,
                                           width=34, state="readonly")
        self.cmb_lg_monitor.pack(side="left", padx=(0, 6))
        self.cmb_lg_monitor.bind("<<ComboboxSelected>>", self._lg_monitor_chg)
        self._style_combo(self.cmb_lg_monitor)
        self._btn(mr, "Refrescar", self._lg_refresh_monitors).pack(side="left")
        lr = tk.Frame(lg, bg=BG2)
        lr.pack(fill="x", padx=10, pady=(4, 4))
        self._btn(lr, "Siguiente modo", self._lg_cycle).pack(side="left")
        self.var_lg_mode = tk.StringVar(value="")
        tk.Label(lr, textvariable=self.var_lg_mode, bg=BG2, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=10)
        lr2 = tk.Frame(lg, bg=BG2)
        lr2.pack(fill="x", padx=10, pady=(0, 4))
        self._btn(lr2, "Diagnosticar DDC/CI", self._lg_diagnose).pack(
            side="left")
        self._btn(lr2, "Calibrar modos…", self._lg_calibrate).pack(
            side="left", padx=8)
        tk.Label(lg, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=(
                     "Solo se escribe en la pantalla seleccionada: si no "
                     "expone DDC/CI no se toca NADA (nunca otra pantalla).")
                 ).pack(padx=10, pady=(0, 8), fill="x")

        p = self._card(right, "GitHub · PR pendiente de revisión", "pr")
        self._enable_var("pr", p)
        pr1 = tk.Frame(p, bg=BG2)
        pr1.pack(fill="x", padx=10, pady=(0, 4))
        self.var_pr_mode = tk.StringVar(
            value="Los que tengo que revisar"
            if self.conf["pr"].get("mode") == "review-requested"
            else "Los que he abierto yo")
        cmb_pr = ttk.Combobox(pr1, textvariable=self.var_pr_mode, width=26,
                              state="readonly", values=[
                                  "Los que tengo que revisar",
                                  "Los que he abierto yo"])
        cmb_pr.pack(side="left", padx=(0, 8))
        self._style_combo(cmb_pr)
        self._btn(pr1, "Abrir en el navegador",
                  self._pr_open).pack(side="left")
        tk.Label(p, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=("Usa el CLI `gh` con tu sesión actual "
                                   "(JorgeMantinan). Pulsa la tecla para "
                                   "reconocer el aviso.")).pack(
            padx=10, pady=(0, 8), fill="x")

        v = self._card(right, "VS Code · abrir todos los proyectos", "vsc")
        self._enable_var("vsc", v)
        fr2 = tk.Frame(v, bg=BG2)
        fr2.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(fr2, text="Carpetas", bg=BG2, fg=FG_DIM, width=8,
                 anchor="w").pack(side="left")
        self.lst_vsc = tk.Listbox(fr2, height=4, bg=BG2, fg=FG,
                                  selectbackground=ACCENT,
                                  selectforeground="#000000",
                                  relief="flat", highlightthickness=0,
                                  font=("Segoe UI", 9), exportselection=False)
        self.lst_vsc.pack(side="left", fill="x", expand=True, padx=(0, 6))
        vb = tk.Frame(v, bg=BG2)
        vb.pack(fill="x", padx=10, pady=(0, 4))
        self._btn(vb, "Añadir carpeta…", self._vsc_add_folder).pack(
            side="left")
        self._btn(vb, "Quitar", self._vsc_del_folder).pack(side="left", padx=6)
        tk.Label(v, bg=BG2, fg=FG_DIM, font=("Segoe UI", 8), justify="left",
                 anchor="w", text=(
                     "Vacío = se abren los proyectos de OpenCode ordenados "
                     "por actividad. Si añades carpetas, se usan solo esas.")
                 ).pack(padx=10, pady=(0, 6), fill="x")
        vr = tk.Frame(v, bg=BG2)
        vr.pack(fill="x", padx=10, pady=(0, 4))
        self._btn(vr, "Abrir todo ahora", self._vsc_open).pack(side="left")
        self.var_vsc_cmd = tk.StringVar(
            value=self.conf["vsc"].get("command", "opencode --continue"))
        ttk.Entry(vr, textvariable=self.var_vsc_cmd, width=24).pack(
            side="left", padx=8)
        tk.Label(vr, text="por terminal", bg=BG2, fg=FG_DIM).pack(side="left")
        # las ventanas YA abiertas no las toca «Abrir todo ahora» (solo
        # procesa las nuevas): este botón rehace las suyas
        vr2 = tk.Frame(v, bg=BG2)
        vr2.pack(fill="x", padx=10, pady=(0, 10))
        self._btn(vr2, "Una sola terminal",
                  self._vsc_fix_terminals).pack(side="left")
        tk.Label(vr2, text="deja UNA terminal en cada ventana abierta "
                           "(las que VS Code restauró)",
                 bg=BG2, fg=FG_DIM, font=("Segoe UI", 8)).pack(
            side="left", padx=8)

        # ------------------------- registro ---------------------------
        # Altura arrastrable: se arrastra la barrita para agrandar o
        # achicar el registro; la medida se guarda en config (log_height).
        self._log_h = int(self.conf.get("log_height") or 150)
        grip = tk.Frame(self, bg=BG3, height=8,
                        cursor="sb_v_double_arrow")
        grip.pack(fill="x", padx=14, pady=(8, 0))
        grip.pack_propagate(False)
        # marca visual centrada para que se vea que es arrastrable
        tk.Frame(grip, bg=FG_DIM, width=46, height=2).place(
            relx=0.5, rely=0.5, anchor="center")
        grip.bind("<ButtonPress-1>", self._log_drag_start)
        grip.bind("<B1-Motion>", self._log_drag_move)
        grip.bind("<Double-Button-1>", self._log_drag_reset)

        lf = tk.Frame(self, bg=BG, height=self._log_h)
        lf.pack(fill="x", padx=14, pady=(4, 10))
        lf.pack_propagate(False)          # la altura manda, no el contenido
        self._log_frame = lf
        tk.Label(lf, text="REGISTRO  ·  arrastra la barra de arriba para "
                          "ampliar  ·  doble clic = tamaño normal",
                 bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        lbox = tk.Frame(lf, bg=BG2)
        lbox.pack(fill="both", expand=True, pady=(4, 0))
        self.log_box = tk.Text(lbox, bg=BG2, fg=FG_DIM, relief="flat",
                               font=("Consolas", 9), state="disabled",
                               highlightthickness=0, bd=0,
                               wrap="none")
        # misma barra que el resto de la app: pulgar azul, fondo negro
        lsb = tk.Scrollbar(lbox, orient="vertical",
                           command=self.log_box.yview,
                           troughcolor="#000000", bg="#2979FF",
                           activebackground="#448AFF",
                           highlightthickness=0, borderwidth=0,
                           relief="flat", width=14)
        self.log_box.configure(yscrollcommand=lsb.set)
        lsb.pack(side="right", fill="y")
        self.log_box.pack(side="left", fill="both", expand=True)

    # ----------------------------------------------------------- helpers UI
    def _btn(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, bg=BG3, fg=FG,
                         activebackground=ACCENT, activeforeground="#000",
                         relief="flat", bd=0, padx=8, pady=3, cursor="hand2",
                         font=("Segoe UI", 9))

    def _card(self, parent, title, key=None):
        f = tk.Frame(parent, bg=BG2, highlightbackground=BG3,
                     highlightthickness=1)
        f.pack(fill="x", pady=(0, 9))
        head = tk.Frame(f, bg=BG2)
        head.pack(fill="x", padx=10, pady=(7, 4))
        tk.Label(head, text=title, bg=BG2, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(side="left")
        if key:
            var = tk.StringVar(value="—")
            self._status_vars[key] = var
            lab = tk.Label(head, textvariable=var, bg=BG2, fg=FG_DIM,
                           font=("Segoe UI", 9))
            lab.pack(side="right")
            self._level_labels[key] = lab
        return f

    def _enable_var(self, name, parent):
        var = tk.BooleanVar(value=bool(self.conf[name].get("enabled", True)))
        setattr(self, "var_en_" + name, var)

        def toggle(*_a):
            on = bool(var.get())
            self.conf[name]["enabled"] = on
            integ = self.integrations.get(name)
            if integ is not None:
                integ.set_enabled(on)
                if on:
                    integ.start()
                else:
                    integ.shutdown()
                    self.post_ui(("status", name, "desactivada", "off"))
                    self.post_ui(("release", name))
            cfg.save(self.conf)

        ttk.Checkbutton(parent, text="Activada", variable=var,
                        style="Card.TCheckbutton",
                        command=toggle).pack(anchor="w", padx=10, pady=(0, 5))

    # --------------------------------------------------------------- scroll
    def _log_drag_start(self, event):
        self._log_drag_y = event.y_root
        self._log_drag_h = self._log_h

    def _log_drag_move(self, event):
        """Arrastrar la barra cambia la altura del registro."""
        dy = self._log_drag_y - event.y_root
        maxh = max(120, self.winfo_height() - 260)
        h = max(70, min(maxh, self._log_drag_h + dy))
        self._log_h = int(h)
        try:
            self._log_frame.configure(height=self._log_h)
        except Exception:
            pass

    def _log_drag_reset(self, _event):
        self._log_h = 150
        try:
            self._log_frame.configure(height=self._log_h)
        except Exception:
            pass

    @staticmethod
    def _is_descendant(widget, ancestor):
        """¿Está `widget` dentro de `ancestor`? (para la rueda del ratón)"""
        try:
            w = widget
            while w is not None:
                if w == ancestor:
                    return True
                w = getattr(w, "master", None)
        except Exception:
            return False
        return False

    def _on_canvas_resize(self, event):
        """El cuerpo ocupa todo el ancho y el scrollregion se actualiza."""
        try:
            self.canvas.itemconfigure(self._canvas_win, width=event.width)
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except Exception:
            pass

    def _on_mousewheel(self, event):
        """Rueda del ratón con dos destinos distintos.

        Trampa de Tk 8.6: la lista desplegable del ComboBox NO es una
        ventana aparte, está ANIDADA bajo el canvas
        (…combobox.popdown.f.l). Por eso mirar solo «¿está dentro del
        canvas?» hacía que la página entera se moviera al rodar sobre la
        lista. Hay que mirar el nombre del widget.
        """
        try:
            widget = event.widget
            path = str(widget)
            if not event.delta:
                return
            delta = -int(event.delta / 120) or (1 if event.delta > 0 else -1)

            if "popdown" in path:
                # mueve SOLO la lista desplegable
                target = widget
                if not hasattr(target, "yview_scroll"):
                    try:
                        target = widget.master        # el frame del listbox
                    except Exception:
                        return
                if hasattr(target, "yview_scroll"):
                    target.yview_scroll(delta, "units")
                return

            # el registro está FUERA del canvas: si la rueda va sobre él,
            # lo mueve a él (antes la rueda no hacía nada ahí)
            log = getattr(self, "log_box", None)
            if log is not None and self._is_descendant(widget, log):
                log.yview_scroll(delta, "units")
                return

            root = str(self.canvas)
            if path != root and not path.startswith(root + "."):
                return            # fuera de la zona scrollable
            self.canvas.yview_scroll(delta, "units")
        except Exception:
            pass

    def _style_combo(self, combo):
        """El interior del desplegable son widgets tk/ttk NORMALES (el
        estilo ttk no les llega): TFrame + Listbox + TScrollbar. Recorre
        todo el subárbol y los oscurece. Sin esto la lista queda con
        fondo blanco y, encima, su barra en blanco y gris."""
        try:
            pop = combo.tk.eval("::ttk::combobox::PopdownWindow "
                               + combo._w)
        except Exception:
            return
        stack = [pop]
        seen = 0
        while stack and seen < 40:
            path = stack.pop()
            seen += 1
            try:
                cls = combo.tk.call("winfo", "class", path)
            except Exception:
                continue
            try:
                kids = combo.tk.splitlist(
                    combo.tk.call("winfo", "children", path))
            except Exception:
                kids = ()
            try:
                if cls == "Listbox":
                    combo.tk.call(path, "configure",
                                  "-background", BG2, "-foreground", FG,
                                  "-selectbackground", ACCENT,
                                  "-selectforeground", "#000000",
                                  "-relief", "flat",
                                  "-highlightthickness", 0,
                                  "-font", ("Segoe UI", 9))
                elif cls in ("TFrame", "ComboboxPopdown", "TScrollbar"):
                    combo.tk.call(path, "configure", "-background", BG2)
            except Exception:
                pass
            stack.extend(kids)

    # ========================================================= mensajes (UI)
    def post_ui(self, msg):
        self.queue.put(msg)

    def _pump(self):
        try:
            while True:
                msg = self.queue.get_nowait()
                try:
                    self._handle(msg)
                except Exception as exc:
                    self._log("ui", "error en %r -> %r" % (msg, exc))
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _handle(self, msg):
        kind = msg[0]
        if kind == "status":
            _, name, text, level = msg
            var = self._status_vars.get(name)
            if var is not None:
                var.set(text)
            lab = self._level_labels.get(name)
            if lab is not None:
                lab.configure(foreground=LEVEL_COLOR.get(level, FG_DIM))
            if name == "lg" and str(text).startswith("modo:"):
                self.var_lg_mode.set(str(text)[5:])
        elif kind == "log":
            self._log(msg[1], msg[2])
        elif kind == "paint":
            owner, color, mode = msg[1], msg[2], msg[3]
            times = msg[4] if len(msg) > 4 else 0
            dimmed = bool(msg[5]) if len(msg) > 5 else False
            self._paint_owner(owner, color, mode, times, dimmed)
        elif kind in ("paint_off", "release"):
            self._paint_owner_off(msg[1])
        elif kind == "release_if_unchanged":
            owner, ts = msg[1], msg[2]
            integ = self.integrations.get(owner)
            if integ is not None and getattr(integ, "last_hit", 0) == ts:
                integ.release()
        elif kind == "opencode_projects":
            self._fill_projects(msg[1])
        elif kind == "device_key":
            self._on_key_press(int(msg[1]))
        elif kind == "ledstate":
            if getattr(self, "_resync_paused", False):
                return                     # prueba de LED en curso
            self._resync_busy = False
            self._resync_at = time.time()
            quiet = getattr(self, "_led_src", "auto") == "auto"
            self._compare_leds(msg[1], fix=True, quiet=quiet)
            self._led_src = "auto"
        elif kind == "oc_url":
            self.var_oc_url.set(msg[1])
        elif kind == "calib":
            calib = getattr(self, "_calib", None)
            if calib and calib.get("add"):
                calib["add"](msg[1])
        elif kind == "calib_done":
            calib = getattr(self, "_calib", None)
            if not calib:
                return
            tag, snap = msg[1], msg[2]
            calib["busy"] = False
            calib["reads"][tag] = snap
            add = calib.get("add")
            if add:
                add("  %s -> %d controles responden" % (tag, len(snap)))
                if not snap:
                    add("  (¿DDC/CI apagado en el OSD?)")
                add("")
            nxt = calib.get("next")
            calib["next"] = None
            if nxt:
                self.after(150, nxt)
        elif kind == "lgmode":
            self.var_lg_mode.set(msg[1])
        elif kind == "rebooted":
            self.after(800, self._after_reboot)
        elif kind == "link":
            text, ok = msg[1], msg[2]
            self.var_link.set("● " + text)
            self.lbl_link.configure(fg=OK if ok else ERR)

    # ------------------------------------------------------------- pintado
    def _keys_with_owner(self, owner):
        return [int(n) for n, k in self.conf["keys"].items()
                if k.get("owner") == owner]

    def _project_folder(self, idx):
        """Carpeta de un slot de proyecto (para mostrar su terminal)."""
        o = self.integrations.get("opencode")
        if o is None:
            return None
        pid = o.slot_project[idx] if idx < len(o.slot_project) else None
        if not pid:
            return None
        for p in o.projects:
            if p.get("id") == pid:
                return p.get("canonical")
        return None

    def slot_color(self, slot):
        colors = self.conf.get("colors", {})
        if slot.startswith("project"):
            return colors.get("project") or colors.get(slot, "#FFFFFF")
        return colors.get(slot, "#444444")

    def set_owner(self, owner, color, mode="solid", dim=False, times=0):
        self.post_ui(("paint", owner, color, mode, times, dim))

    def set_owner_off(self, owner):
        """Apaga las teclas de esa integración (estado de reposo)."""
        self.post_ui(("paint_off", owner))

    def _paint_owner_off(self, owner):
        for n in self._keys_with_owner(owner):
            # YA está apagada -> no se reenvía. El refresco llega a 2/s
            # (los eventos de OpenCode) y reenviar el mismo «LED n OFF»
            # llenaba el registro de comprobaciones sin cambiar nada.
            # Si el teclado se desvía, lo corrige la autoreparación
            # (GETLED cada 6 s), que SÍ llama a _paint_key directamente.
            if self.key_modes.get(n) == "solid" \
                    and self.key_colors.get(n) == (0, 0, 0):
                continue
            self._paint_key(n, (0, 0, 0), "solid", 0)

    def _paint_owner(self, owner, color, mode, times, dimmed=False):
        # NUNCA se atenúa: los LED van a brillo máximo porque las teclas
        # tapan el foco. `dimmed` se ignora a proposito.
        rgb = cfg.hex_to_rgb(color)
        for n in self._keys_with_owner(owner):
            # mismo estado en el panel y en el teclado -> no se reenvía
            # (mismo motivo que en _paint_owner_off)
            if times == 0 and self.key_modes.get(n) == mode \
                    and self.key_colors.get(n) == rgb:
                continue
            self._paint_key(n, rgb, mode, times)

    def _release_owner(self, owner):
        for n in self._keys_with_owner(owner):
            entry = self.conf["keys"].get(str(n), {})
            self._paint_key(n, cfg.hex_to_rgb(entry.get("color", "#000000")),
                            "solid", 0)

    def _blink_ms(self):
        """Duración de medio parpadeo (idéntica en la ventana y en el
        teclado). Por defecto 510 ms = 3× más lento que los 170 ms."""
        try:
            return max(50, int(self.conf.get("states", {}).get("blink_ms",
                                                               510)))
        except Exception:
            return 510

    def _paint_key(self, n, rgb, mode, times=0, sync=True):
        self.key_colors[n] = rgb
        self.key_modes[n] = mode
        # SIN ESTO el panel solo se pintaba a sí mismo y el teclado fisico
        # nunca recibía el estado (por eso solo se veían los parpadeos que
        # mandaba el propio firmware).
        if sync:
            link = getattr(self, "link", None)
            if link is not None:
                try:
                    if mode == "blink":
                        ms = self._blink_ms()
                        link.blink(n, rgb, ms, ms, times)
                    elif mode == "pulse":
                        link.pulse(n, rgb)
                    elif rgb == (0, 0, 0):
                        link.led_off(n)
                    else:
                        link.set_led(n, rgb)
                except Exception:
                    pass
        w = self.key_widgets.get(n)
        if w is None:
            return
        self._cancel_anim(n)
        w.configure(bg=cfg.rgb_to_hex(rgb), fg=on_color(rgb))
        if mode in ("blink", "pulse"):
            self._animate(n, mode, True, times)

    def _cancel_anim(self, n):
        job = self._blink_jobs.pop(n, None)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

    def _animate(self, n, mode, phase, times):
        if self.key_modes.get(n) != mode:
            return
        w = self.key_widgets.get(n)
        if w is None:
            return
        rgb = self.key_colors[n]
        shown = rgb if phase else (cfg.dim(rgb, 0.15) if mode == "pulse"
                                   else (0, 0, 0))
        try:
            w.configure(bg=cfg.rgb_to_hex(shown))
        except Exception:
            return
        if not phase:
            if times and times <= 1:
                self._paint_key(n, rgb, "solid", 0)
                return
            times = max(0, times - 1) if times else 0
        if mode == "blink":
            delay = self._blink_ms()
        else:
            # respiración: el firmware usa un ciclo de 2,4 s (1,2 s subiendo)
            delay = 1200
        self._blink_jobs[n] = self.after(delay, self._animate, n, mode,
                                         not phase, times)

    def _flash(self, n):
        w = self.key_widgets.get(n)
        if w is None:
            return
        old = cfg.rgb_to_hex(self.key_colors.get(n, (0, 0, 0)))
        w.configure(bg="#ffffff", fg="#000")
        self.after(90, lambda: w.configure(
            bg=old, fg=on_color(self.key_colors.get(n, (0, 0, 0)))))

    # -------------------------------------------------------- enlace serie
    def _on_link_status(self, ok, text):
        self.post_ui(("link", text, ok))

    def _on_device_line(self, line):
        if line.startswith("EVT DOWN"):
            try:
                self.post_ui(("device_key", int(line.split()[2])))
            except Exception:
                pass
            return
        if line.startswith("LEDSTATE"):
            self.post_ui(("ledstate", line))
            return
        if line.startswith("BOOT"):
            self._log_ui("serial", "firmware: %s" % line)
            self.post_ui(("rebooted",))
            return
        if line.startswith("ERR"):
            self._log_ui("serial", "firmware dice: %s" % line)
            return
        if line.startswith("OK"):
            # acuse de recibo («OK LED», «OK MAP 3 panel»…): confirma que
            # el teclado recibió el comando, pero el comando ya está en el
            # registro con «→» y este era MITAD de todas las líneas
            return
        self._log_ui("serial", "« %s" % line)

    def _on_key_press(self, n):
        entry = self.conf["keys"].get(str(n))
        if not entry:
            return
        self._flash(n)
        owner = entry.get("owner")
        if not owner:
            return

        # las teclas de proyecto no son una integración con ese nombre:
        # su integración es "opencode"
        if owner.startswith("project"):
            integ = self.integrations.get("opencode")
        else:
            integ = self.integrations.get(owner)

        if owner == "gmail" and integ:
            integ.acknowledge()
        elif owner == "teams" and integ:
            integ.acknowledge()
        elif owner == "spotify" and integ:
            integ.toggle()
        elif owner == "lg" and integ:
            self._lg_cycle()
        elif owner == "pr" and integ:
            integ.acknowledge()
        elif owner == "vsc":
            self._vsc_open()
        elif owner == "vscmove":
            self._vsc_move()
        elif owner == "off":
            self._toggle_teclado()
        elif owner.startswith("project") and integ:
            try:
                idx = int(owner[len("project"):]) - 1
            except ValueError:
                return
            if not (0 <= idx < len(integ.slot_state)):
                return
            # 1) se para el parpadeo de «TERMINADO»
            if integ.slot_state[idx] == "done":
                integ.slot_done[idx] = False
                integ.slot_state[idx] = "idle"
                integ._painted[idx] = ""
                integ._paint(idx, "idle")
            # 2) se muestra la terminal de esa sesión
            folder = self._project_folder(idx)
            vsc = self.integrations.get("vsc")
            if folder and vsc:
                self._log("vsc", "mostrando la sesión de %s" % folder)
                threading.Thread(target=vsc.open_project, args=(folder,),
                                 daemon=True, name="vsc-project").start()
            else:
                self._log("vsc", "el slot %d no tiene carpeta asignada "
                                 "(está en «(automático)» y sin sesión)"
                          % (idx + 1))

    # ------------------------------------------------------------- teclas
    def _key_short(self, n):
        entry = self.conf["keys"].get(str(n), {})
        owner = entry.get("owner")
        if owner:
            return KEY_SHORT.get(owner, str(owner)[:7])
        action = entry.get("action", "none")
        if action in ("none", "panel"):
            return ""
        value = action.split(":", 1)[1] if ":" in action else action
        return value[:7]

    def _key_tooltip(self, n):
        entry = self.conf["keys"].get(str(n), {})
        owner = entry.get("owner")
        action = entry.get("action", "none")
        value = action.split(":", 1)[1] if ":" in action else ""
        pos = ""
        for r, row in enumerate(cfg.ROWS_TOP_DOWN):
            if n in row:
                pos = "fila %d · columna %d" % (r + 1, row.index(n) + 1)
        return "\n".join([
            "TECLA %d   (%s)" % (n, pos),
            "→ %s" % (cfg.OWNERS.get(owner) or "(sin propietario)"),
            "acción: %s%s" % (action, "  " + value if value else ""),
            "color: %s" % entry.get("color", "#000000"),
            "",
            "clic para editarla",
        ])

    def _show_key_tip(self, n):
        self._hide_key_tip()
        tip = tk.Toplevel(self)
        tip.wm_overrideredirect(True)
        tip.configure(bg="#000000")
        tk.Label(tip, text=self._key_tooltip(n), bg="#000000", fg="#FFFFFF",
                 justify="left", font=("Segoe UI", 9), padx=9, pady=7,
                 relief="solid", bd=1, highlightthickness=0,
                 highlightbackground="#2979FF").pack()
        self._tip = tip
        w = self.key_widgets[n]
        tip.update_idletasks()
        tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
        x = w.winfo_rootx() + w.winfo_width() + 6
        y = w.winfo_rooty()
        if x + tw > self.winfo_rootx() + self.winfo_width() - 6:
            x = w.winfo_rootx() - tw - 6
        if x < self.winfo_rootx() + 6:
            x = self.winfo_rootx() + 6
        if y + th > self.winfo_rooty() + self.winfo_height() - 6:
            y = w.winfo_rooty() - th - 6
        if y < self.winfo_rooty() + 6:
            y = self.winfo_rooty() + 6
        tip.geometry("+%d+%d" % (x, y))

    def _hide_key_tip(self):
        tip = getattr(self, "_tip", None)
        if tip is not None:
            try:
                tip.destroy()
            except Exception:
                pass
            self._tip = None

    # ------------------------------------------------------- configuración
    def _apply_config_to_widgets(self):
        for n in range(cfg.KEY_COUNT):
            entry = self.conf["keys"].get(str(n), {})
            rgb = cfg.hex_to_rgb(entry.get("color", "#000000"))
            self._paint_key(n, rgb, "solid")
            self.key_widgets[n].configure(text=self._key_short(n))
        for slot, sw, _cb in self.slot_widgets:
            sw.configure(bg=self.slot_color(slot))
        self._vsc_folders_refresh()

    def _compare_leds(self, line, fix=True, quiet=False):
        """Compara el estado REAL del teclado con el que cree el panel.

        Si `fix` está activado, manda de vuelta el color del panel a las
        teclas que difieran y lo deja anotado en el registro: así el
        teclado siempre acaba mostrando lo que muestra el panel, y se ve
        cuál era el desajuste. `quiet` evita llenar el registro con el
        «todo correcto» de cada autocomprobación automática.
        """
        MODES = {0: "off", 1: "solid", 2: "blink", 3: "pulse"}
        try:
            body = line.split(None, 1)[1]
        except Exception:
            self._log("led", "LEDSTATE ilegible: %s" % line)
            return
        device = {}
        for item in body.split():
            parts = item.split(":")
            if len(parts) != 5:
                continue
            n, mode, r, g, b = (int(p) for p in parts)
            device[n] = (MODES.get(mode, "?"), (r, g, b))
        if not device:
            self._log("led", "el teclado no devolvió estado")
            return
        malos = 0
        for n in range(cfg.KEY_COUNT):
            d_mode, d_rgb = device.get(n, ("?", (0, 0, 0)))
            p_mode = self.key_modes.get(n, "solid")
            p_rgb = self.key_colors.get(n, (0, 0, 0))
            # «apagado» del panel == «off» del teclado. OJO: el firmware
            # reporta su estado «apagado» como mode=1 (solid) con color
            # negro, no como mode=0; si solo se miraba el mode, cada tecla
            # negra salía como DESAJUSTE en cada comprobación y se
            # reenviaba «LED n OFF» sin parar (ruido en el registro y en
            # el bus serie).
            p_off = (p_mode == "solid" and p_rgb == (0, 0, 0))
            d_off = (d_mode == "off") or (d_rgb == (0, 0, 0))
            coincide = (p_off == d_off) and (
                p_off or (d_rgb == p_rgb and d_mode == p_mode))
            if coincide:
                continue
            malos += 1
            dueño = self.conf["keys"].get(str(n), {}).get("owner") or "libre"
            self._log("led", "DESAJUSTE tecla %d (%s): panel=%s%s "
                             "teclado=%s%s"
                      % (n, dueño, p_mode, cfg.rgb_to_hex(p_rgb),
                         d_mode, cfg.rgb_to_hex(d_rgb)))
            if fix:
                try:
                    self._paint_key(n, p_rgb, p_mode, 0)
                    self._log("led", "CORREGIDO tecla %d -> %s%s"
                              % (n, p_mode, cfg.rgb_to_hex(p_rgb)))
                except Exception as exc:
                    self._log("led", "no se pudo corregir la %d: %r"
                              % (n, exc))
        if malos == 0:
            if not quiet:
                self._log("led", "LED del teclado == panel en las 16 teclas")
        else:
            self._log("led", "%d teclas desincronizadas (corregidas)"
                      % malos)

    def _resync_loop(self):
        """Cada 6 s le pregunta al teclado qué tiene y lo vuelve a poner
        como en el panel (autoreparación + registro de cada corrección)."""
        try:
            if not getattr(self, "_resync_paused", False):
                if self._resync_busy and time.time() - self._resync_at > 5:
                    self._resync_busy = False      # no respondió: se reintenta
                if not self._resync_busy:
                    self._resync_busy = True
                    self._resync_at = time.time()
                    self.link.send("GETLED")
        except Exception:
            self._resync_busy = False
        self.after(6000, self._resync_loop)

    def _led_test(self):
        """Muestra VERDE -> AZUL -> ROJO -> BLANCO en la tecla Spotify
        durante 4 s cada uno, para ver qué colores pinta de verdad el LED."""
        if getattr(self, "_led_test_running", False):
            return
        self._led_test_running = True
        self._resync_paused = True
        secuencia = [((0, 255, 0), "VERDE puro"),
                     ((0, 0, 255), "AZUL puro"),
                     ((255, 0, 0), "ROJO puro"),
                     ((255, 255, 255), "BLANCO puro")]
        self._log("led", "PRUEBA: verás VERDE→AZUL→ROJO→BLANCO en la tecla "
                         "Spotify, 4 s cada uno")

        def paso(i=0):
            if i >= len(secuencia):
                self._led_test_running = False
                self._resync_paused = False
                self._log("led", "PRUEBA terminada: vuelvo al color del panel")
                rgb = self.key_colors.get(10, (0, 0, 0))
                self._paint_key(10, rgb, self.key_modes.get(10, "solid"), 0)
                return
            rgb, nombre = secuencia[i]
            self.key_colors[10] = rgb
            self.key_modes[10] = "solid"
            self.key_widgets[10].configure(bg=cfg.rgb_to_hex(rgb),
                                           fg=on_color(rgb))
            self.link.set_led(10, rgb)
            self._log("led", "PRUEBA %d/4: tecla 10 = %s (RGB %s)"
                      % (i + 1, nombre, rgb))
            self.after(4000, paso, i + 1)

        paso()

    def _check_leds(self):
        """Pide al teclado su estado real y lo compara con el panel."""
        self._log("led", "pidiendo el estado real de los LED…")
        self._led_src = "manual"
        self._resync_busy = True
        self._resync_at = time.time()
        self.link.send("GETLED")

    def _sync_keys(self):
        """Reenvía al teclado el estado EXACTO que muestra el panel.

        Sirve para curar cualquier desajuste (el firmware se recarga solo
        al cambiar code.py y entonces repinta con su keymap.json).
        """
        link = getattr(self, "link", None)
        if link is None:
            return
        enviados = 0
        desajustes = 0
        for n in range(cfg.KEY_COUNT):
            entry = self.conf["keys"].get(str(n), {})
            widget = self.key_widgets.get(n)
            try:
                link.set_action(n, entry.get("action", "none"),
                                entry.get("owner") or "")
                rgb = self.key_colors.get(n, (0, 0, 0))
                mode = self.key_modes.get(n, "solid")
                if mode == "blink":
                    ms = self._blink_ms()
                    link.blink(n, rgb, ms, ms, 0)
                elif mode == "pulse":
                    link.pulse(n, rgb)
                elif rgb == (0, 0, 0):
                    link.led_off(n)
                else:
                    link.set_led(n, rgb)
                enviados += 1
                if widget is not None and mode == "solid":
                    drawn = str(widget.cget("bg")).lower()
                    sent = cfg.rgb_to_hex(rgb).lower()
                    if drawn != sent:
                        desajustes += 1
                        self._log("led", "DESAJUSTE tecla %d (%s): panel=%s "
                                          "enviado=%s"
                                  % (n, entry.get("owner") or "libre",
                                     drawn, sent))
            except Exception as exc:
                self._log("led", "tecla %d: %r" % (n, exc))
        try:
            link.brightness(int(self.var_bright.get()))
        except Exception:
            pass
        self._log("led", "%d teclas reenviadas · %d desajustes"
                  % (enviados, desajustes))
        if desajustes == 0:
            self._log("led", "panel y teclado coinciden")

    def _initial_push(self, verbose=True):
        """Vuelco al teclado: brillo, mapa de teclas y color de cada una.

        `verbose=False` lo usa la tecla «Apagar» para reencender sin
        llenar el registro con el mapa completo.
        """
        try:
            try:
                self.link.brightness(self.conf.get("brightness", 100))
            except Exception as exc:
                self._log("serial", "no se pudo poner el brillo: %r" % exc)
            for n in range(cfg.KEY_COUNT):
                entry = self.conf["keys"].get(str(n), {})
                owner = entry.get("owner")
                rgb = cfg.hex_to_rgb(entry.get("color", "#000000"))
                # cada tecla por separado: si una falla no se lleva por
                # delante a las demás y quedan desincronizadas
                try:
                    self.link.set_action(n, entry.get("action", "none"),
                                         owner or "")
                    if owner in cfg.ACTION_OWNERS:
                        # botones de acción (LG, VS Code): siempre
                        # encendidos para que se localicen
                        self._paint_key(n, rgb, "solid")
                    elif owner:
                        # indicadores: apagados hasta que haya algo
                        self._paint_key(n, (0, 0, 0), "solid")
                    else:
                        # tecla suelta: su color de reposo
                        self._paint_key(n, rgb, "solid")
                except Exception as exc:
                    self._log("serial", "tecla %d sin sincronizar: %r"
                              % (n, exc))
        except Exception as exc:
            self._log("serial", "no se pudo aplicar la config: %r" % exc)
        # el fichero del teclado debe reflejar el config… pero SOLO si
        # ha cambiado: reescribirlo sin cambios recargaba el firmware
        # (BOOT) en bucle y el teclado parpadeaba sin parar
        res = self._write_remote_keymap()
        if verbose:
            if res == "escrito":
                self._log("config", "keymap.json escrito en la unidad "
                                    "(el teclado se recarga)")
            elif res == "igual":
                self._log("config", "keymap.json sin cambios (no se toca)")
            # vuelco el mapa real que maneja ESTA instancia: así se ve si el
            # config en memoria difiere del fichero
            self._log("config", "mapa de teclas en memoria:")
            for n in range(cfg.KEY_COUNT):
                e = self.conf["keys"].get(str(n), {})
                if e.get("owner") or e.get("action") not in (None, "none"):
                    self._log("config", "   %2d -> %-10s %-9s %s"
                              % (n, e.get("owner") or "(libre)",
                                 e.get("color"),
                                 e.get("action")))
        for name in ("opencode", "gmail", "teams", "spotify", "lg",
                     "pr", "vsc"):
            integ = self.integrations.get(name)
            if integ is None:
                continue
            if integ.enabled:
                integ.start()
            else:
                self.post_ui(("status", name, "desactivada", "off"))

    def _repintar(self, verbose=True):
        """Vuelco al teclado + repintado del estado ACTUAL.

        `_initial_push` solo deja los colores de REPOSO: los indicadores
        salen apagados, así que cualquier parpadeo de «TERMINADO» en
        marcha moría con cada BOOT (P4 dejó de parpadear justo cuando el
        teclado se reinició). Después del push se le pide a cada
        integración que repinte LO QUE HAYA AHORA MISMO.

        Lo usa el arranque tras un BOOT (`_after_reboot`) y la tecla
        roja al reencender el teclado (`verbose=False`: sin volcar el
        mapa completo en el registro).
        """
        self._initial_push(verbose=verbose)
        for integ in self.integrations.values():
            fn = getattr(integ, "refresh", None)
            if fn is None:
                continue
            try:
                fn(force=True)
            except TypeError:
                # refresh() sin argumento (integraciones de otro estilo)
                try:
                    fn()
                except Exception as exc:
                    self._log("ui", "repintado de %s: %r"
                              % (getattr(integ, "name", "?"), exc))
            except Exception as exc:
                self._log("ui", "repintado de %s: %r"
                          % (getattr(integ, "name", "?"), exc))
        if verbose:
            self._log("led", "estado repintado tras el reinicio del teclado")

    def _after_reboot(self):
        """Tras un reinicio del teclado: vuelco y repintado del estado."""
        self._repintar(verbose=True)

    def _brightness_changed(self):
        self.conf["brightness"] = int(self.var_bright.get())
        self.link.brightness(self.conf["brightness"])

    def _save(self):
        self.conf["brightness"] = int(self.var_bright.get())
        self.conf["gmail"]["user"] = self.var_gmail_user.get().strip()
        self.conf["opencode"]["url"] = self.var_oc_url.get().strip()
        self.conf["vsc"]["command"] = self.var_vsc_cmd.get().strip()
        self.conf["pr"]["mode"] = (
            "authored" if self.var_pr_mode.get() == "Los que he abierto yo"
            else "review-requested")
        label = self.var_lg_monitor.get()
        # solo se cambia el objetivo si el usuario eligió otra pantalla en
        # el selector (_lg_monitor_chg): si el combo cayó en una por
        # defecto, «Guardar» no debe pisar la configurada (la LG)
        if getattr(self, "_lg_monitor_user_picked", False):
            mid = (getattr(self, "_lg_monitor_labels", {}) or {}).get(label)
            if mid:
                self.conf["lg"]["match"] = mid
            self._lg_monitor_user_picked = False
        names = list(self._slot_vars)
        for idx, slot in enumerate(names):
            name = self._slot_vars[slot].get()
            self.conf["opencode"]["slots"][idx] = self._project_names.get(
                name, "") if name else ""
        cfg.save(self.conf)
        cfg.save_secrets(self.secrets)
        ok = self._write_remote_keymap()
        for n in range(cfg.KEY_COUNT):
            entry = self.conf["keys"].get(str(n), {})
            self.link.set_action(n, entry.get("action", "none"),
                                 entry.get("owner") or "")
        self.link.brightness(self.conf["brightness"])
        self._log("config", "guardado en %s" % cfg.CONFIG_PATH)
        if ok == "escrito":
            self._log("config", "keymap.json escrito en %s" % self.drive)
        elif ok == "igual":
            self._log("config", "keymap.json ya estaba al día")
        else:
            self._log("config", "AVISO: no se pudo escribir keymap.json "
                                "en la unidad del teclado")

    def _write_remote_keymap(self):
        """Escribe `keymap.json` en la unidad del teclado SOLO si cambió.

        Devuelve "escrito" | "igual" | False (error o sin unidad).

        No tocar el fichero si ya es igual es CRUCIAL: escribir en la
        unidad CIRCUITPY hace que CircuitPython recargue el código (BOOT)
        y, como el arranque del firmware vuelve a llamar a
        `_initial_push`, se volvía a escribir → **BUCLE**: el teclado se
        reiniciaba cada pocos segundos y sus LED se encendían con los
        colores de keymap.json (parpadeo constante en todo el teclado).
        """
        if not self.drive:
            return False
        try:
            keys = []
            for n in range(cfg.KEY_COUNT):
                e = self.conf["keys"].get(str(n), {})
                rgb = cfg.hex_to_rgb(e.get("color", "#000000"))
                keys.append({"a": e.get("action", "none"),
                             "n": e.get("owner") or "",
                             "c": list(rgb)})
            nuevo = {"v": 1, "keys": keys}
            final = self.drive + "keymap.json"

            # ¿ya está escrito con este mismo contenido? -> NO se toca
            # (también se compara por contenido y no por texto, para que
            # un formato distinto no dispare una reescritura inútil)
            try:
                with open(final, encoding="utf-8") as fh:
                    if json.load(fh) == nuevo:
                        return "igual"
            except Exception:
                pass                    # no existe o ilegible: se escribe

            # se escribe en un temporal y se renombra: si se cortara a
            # mitad (o el firmware lo estuviera leyendo) el fichero
            # principal nunca quedaría vacío/corrupto
            tmp = self.drive + "keymap.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(nuevo, fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, final)
            # verificación: si no es JSON válido, se reescribe directo
            with open(final, encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict) or len(data.get("keys", [])) != 16:
                raise ValueError("keymap.json inválido tras escribir")
            return "escrito"
        except Exception as exc:
            self._log("config", "keymap.json: %r" % exc)
            return False

    def _all_off(self):
        self.link.all_off()
        for n in range(cfg.KEY_COUNT):
            self._cancel_anim(n)
            self.key_modes[n] = "solid"
            self._paint_key(n, (0, 0, 0), "solid")
        self._log("led", "todos los LED apagados")

    def _all_on(self):
        """Devuelve cada LED a su color de reposo (brillo máximo)."""
        for n in range(cfg.KEY_COUNT):
            entry = self.conf["keys"].get(str(n), {})
            rgb = cfg.hex_to_rgb(entry.get("color", "#000000"))
            self._paint_key(n, rgb, "solid", 0)
            self.link.set_led(n, rgb)
        self.link.brightness(int(self.var_bright.get()))
        self._log("led", "todos los LED encendidos con su color")

    def _toggle_teclado(self):
        """Tecla ROJA de la esquina superior derecha: apaga TODO el
        teclado o lo reenciende.

        Al apagar, el teclado queda a oscuras para dejar de trabajar. Al
        volver a pulsar se repinta el estado REAL: los indicadores sin
        aviso se quedan apagados y los «TERMINADO» vuelven a parpadear
        (no los colores de reposo, que encenderían todo sin motivo).
        """
        if any(self.key_colors.get(n) != (0, 0, 0)
               for n in range(cfg.KEY_COUNT)):
            self._all_off()
        else:
            self._repintar(verbose=False)
            self._log("led", "teclado reencendido con el estado real")

    def _vsc_open(self):
        v = self.integrations.get("vsc")
        if v is None:
            return
        self.conf["vsc"]["command"] = self.var_vsc_cmd.get().strip()
        threading.Thread(target=v.open_all, daemon=True, name="vsc-open").start()

    def _vsc_fix_terminals(self):
        """«Una sola terminal»: rehace las terminales de las ventanas
        que ya están abiertas (matando las que VS Code restauró)."""
        v = self.integrations.get("vsc")
        if v is None:
            return
        self.conf["vsc"]["command"] = self.var_vsc_cmd.get().strip()
        threading.Thread(target=v.fix_terminals, daemon=True,
                         name="vsc-terminals").start()

    def _vsc_move(self):
        """Tecla «Mover» (arriba-izquierda): ventanas a la OTRA pantalla.

        Alterna izquierda/derecha siempre en malla (3 columnas). Va en un
        hilo porque mueve ventanas y no debe congelar el panel.
        """
        v = self.integrations.get("vsc")
        if v is None:
            return
        threading.Thread(target=v.move_between_screens, daemon=True,
                         name="vsc-move").start()

    def _vsc_folders_refresh(self):
        if not hasattr(self, "lst_vsc"):
            return
        self.lst_vsc.delete(0, "end")
        for folder in self.conf["vsc"].get("folders", []):
            self.lst_vsc.insert("end", folder)

    def _vsc_add_folder(self):
        from tkinter import filedialog
        import os
        folder = filedialog.askdirectory(
            title="Carpeta que se abrirá en VS Code", parent=self,
            initialdir=os.path.expanduser("~"))
        if not folder:
            return
        folders = self.conf["vsc"].setdefault("folders", [])
        if folder not in folders:
            folders.append(folder)
        self._vsc_folders_refresh()
        cfg.save(self.conf)
        self._log("vsc", "carpeta añadida: %s" % folder)

    def _vsc_del_folder(self):
        if not hasattr(self, "lst_vsc"):
            return
        sel = self.lst_vsc.curselection()
        if not sel:
            return
        folders = self.conf["vsc"].setdefault("folders", [])
        removed = folders.pop(int(sel[0]))
        self._vsc_folders_refresh()
        cfg.save(self.conf)
        self._log("vsc", "carpeta quitada: %s" % removed)

    def _pr_open(self):
        p = self.integrations.get("pr")
        if p is None:
            return
        threading.Thread(target=p.open_in_browser, daemon=True).start()

    def _reboot(self):
        if messagebox.askyesno("Reiniciar",
                               "¿Reiniciar el Keybow 2040?"):
            self.link.reboot()

    def _log(self, source, text):
        line = "%s  %-11s %s" % (time.strftime("%H:%M:%S"), source, text)
        self.log_lines.append(line)
        del self.log_lines[:-400]
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except Exception:
            pass
        # además a fichero, para poder leerlo sin tener que copiarlo a mano
        try:
            path = cfg.DATA_DIR / "registro.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            if path.stat().st_size > 800_000:
                txt = path.read_text(encoding="utf-8")
                path.write_text(txt[-300_000:], encoding="utf-8")
        except Exception:
            pass

    def _log_ui(self, source, text):
        """Versión segura: va por la cola, nunca toca Tk desde otro hilo."""
        self.post_ui(("log", source, text))

    # ----------------------------------------------------------- acciones
    def _oc_discover(self, abrir_vsc=False):
        """Descubre el servidor de OpenCode y recarga la lista de proyectos.

        `abrir_vsc` es True cuando lo lanza el botón «Recargar proyectos»
        (no «Descubrir»): en ese caso, si VS Code no está abierto con los
        proyectos de la lista de arriba (filas P1..P8), se abren solos
        como con el botón de VS Code.
        """
        self.conf["opencode"]["url"] = self.var_oc_url.get().strip()
        o = self.integrations["opencode"]
        o.base = self.conf["opencode"]["url"].rstrip("/")
        if abrir_vsc:
            # se lee aquí (hilo de Tk) y no en el worker: no se puede tocar
            # un var de Tk desde otro hilo
            self.conf["vsc"]["command"] = self.var_vsc_cmd.get().strip()
        threading.Thread(target=self._oc_discover_worker, args=(abrir_vsc,),
                         daemon=True, name="oc-discover").start()

    def _oc_discover_worker(self, abrir_vsc=False):
        o = self.integrations["opencode"]
        base = o.discover()
        if base:
            self.post_ui(("oc_url", base))
            projects = o.fetch_projects()
            self.post_ui(("opencode_projects", projects))
            # además de recargar la lista, se sueltan los proyectos que
            # ya no están abiertos: si cierras uno, su botón desaparece
            o.reload()
            # «Recargar proyectos»: si VS Code no estaba abierto con los
            # proyectos de la lista de ARRIBO (filas P1..P8), se abren
            # ahora por el mismo camino que el botón de VS Code; los que
            # ya estaban abiertos no se tocan
            if abrir_vsc:
                vsc = self.integrations.get("vsc")
                if vsc is not None:
                    vsc.open_missing()
        else:
            self._log("opencode", "no hay servidor de OpenCode en marcha")

    def _fill_projects(self, projects):
        names = ["(automático)"]
        self._project_names = {"(automático)": ""}
        for p in projects:
            path = p.get("canonical") or p.get("id", "")
            short = path.rstrip("\\/").replace("/", "\\").split("\\")[-1]
            label = short or path
            while label in self._project_names:
                label += " ·"
            names.append(label)
            self._project_names[label] = p.get("id", "")
        for i, (slot, _sw, cb) in enumerate(self.slot_widgets):
            cb.configure(values=names)
            pid = (self.conf["opencode"].get("slots") or [""] * 8)[i]
            current = "(automático)"
            for label, value in self._project_names.items():
                if value and value == pid:
                    current = label
                    break
            self._slot_vars[slot].set(current)
        self._log("opencode", "%d proyectos listos" % len(projects))

    def _slot_changed(self, slot):
        idx = list(self._slot_vars).index(slot)
        name = self._slot_vars[slot].get()
        self.conf["opencode"]["slots"][idx] = self._project_names.get(name, "")
        # se guarda YA: si no, lo que elijas a mano solo vivía en memoria
        # y al reiniciar la app el slot volvía a «(automático)» (y el
        # proyecto fijado desaparecía de la lista de arriba)
        cfg.save(self.conf)

    def _pick_slot_color(self, slot):
        # Los 8 proyectos comparten un único color
        key = "project" if slot.startswith("project") else slot
        current = self.conf["colors"].get(key) or self.slot_color(slot)
        color = colorchooser.askcolor(current,
                                      title="Color · " + key, parent=self)
        if color and color[1]:
            self.conf["colors"][key] = color[1]
            if key == "project":
                for i in range(1, 9):
                    self.conf["colors"]["project%d" % i] = color[1]
            for s, sw, _cb in self.slot_widgets:
                if s.startswith(key):
                    sw.configure(bg=color[1])
            o = self.integrations.get("opencode")
            if o:
                o.refresh(force=True)
            cfg.save(self.conf)

    def _oc_clear(self):
        o = self.integrations.get("opencode")
        if o:
            o.clear_finished()

    def _gmail_password(self):
        # El correo se toma del campo en este momento: si el usuario teclea
        # la cuenta y pulsa este boton sin pulsar antes «Guardar», antes se
        # quedaba vacio y salia «falta correo o contraseña».
        user = self.var_gmail_user.get().strip()
        if not user:
            messagebox.showwarning(
                "Gmail", "Escribe primero la cuenta de correo arriba.",
                parent=self)
            return
        value = simpledialog.askstring(
            "Gmail", "Contraseña de aplicación de Google\n"
            "(myaccount.google.com/apppasswords)\n\n"
            "Se guarda solo en este equipo:\n%s" % cfg.SECRETS_PATH,
            show="*", parent=self)
        if not value:
            return
        # Google la muestra en bloques de 4: se quitan espacios y guiones
        password = "".join(ch for ch in value if ch.isalnum())
        if len(password) != 16:
            messagebox.showwarning(
                "Gmail",
                "Una contraseña de aplicación tiene 16 letras.\n"
                "Has puesto %d. Revisa que la hayas copiado completa."
                % len(password), parent=self)
            return
        self.secrets["gmail_password"] = password
        self.conf["gmail"]["user"] = user
        self.conf["gmail"]["enabled"] = True
        cfg.save(self.conf)
        cfg.save_secrets(self.secrets)
        g = self.integrations["gmail"]
        g.set_enabled(True)
        self.var_en_gmail.set(True)
        if g.is_alive():
            g.shutdown()
        self.after(600, g.start)
        self._log("gmail", "guardada la cuenta %s, reconectando" % user)

    def _open_notify_settings(self):
        import os
        os.startfile("ms-settings:notifications")
        self._log("teams", "activa el permiso de notificaciones para "
                           "python.exe y vuelve a marcar 'Activada'")

    def _spotify_launch(self):
        self.integrations["spotify"].launch()

    def _spotify_toggle(self):
        threading.Thread(target=self.integrations["spotify"].toggle,
                         daemon=True).start()

    def _lg_cycle(self):
        def work():
            self.integrations["lg"].cycle()
            self.post_ui(("lgmode", self.integrations["lg"].current_name()))
        threading.Thread(target=work, daemon=True, name="lg-cycle").start()

    def _lg_refresh_monitors(self):
        lg = self.integrations.get("lg")
        if lg is None:
            return
        mons = lg.available_monitors()
        self._lg_monitor_labels = {}
        labels = []
        for m in mons:
            label = "%s · %s%s" % (m["id"], m["name"],
                                   "" if m["has_ddc"] else "  (sin DDC)")
            labels.append(label)
            self._lg_monitor_labels[label] = m["id"]
        self.cmb_lg_monitor.configure(values=labels)
        current = self.conf["lg"].get("match", "")
        chosen = None
        for label, mid in self._lg_monitor_labels.items():
            if mid.upper() == str(current).upper():
                chosen = label
                break
        if chosen is None and labels:
            # por defecto la LG, NO la primera que enumere Windows (BenQ)
            from .. import config as cfg
            pref = str(cfg.DEFAULT.get("lg", {}).get("match", "")).upper()
            for label, mid in self._lg_monitor_labels.items():
                if str(mid).upper() == pref:
                    chosen = label
                    break
            if chosen is None:
                for label, mid in self._lg_monitor_labels.items():
                    if not label.endswith("(sin DDC)"):
                        chosen = label
                        break
                chosen = chosen or labels[0]
            if str(self._lg_monitor_labels[chosen]).upper() != \
                    str(current).upper():
                self._log("lg", "la pantalla '%s' no está conectada: "
                                "seleccionada %s" % (current, chosen))
        if chosen:
            self.var_lg_monitor.set(chosen)
        self._log("lg", "pantallas detectadas: " + ("; ".join(labels) or "ninguna"))

    def _lg_monitor_chg(self, _event=None):
        label = self.var_lg_monitor.get()
        mid = (getattr(self, "_lg_monitor_labels", {}) or {}).get(label, label)
        self.conf["lg"]["match"] = mid
        self._lg_monitor_user_picked = True
        lg = self.integrations.get("lg")
        if lg is None:
            return
        lg.close()
        ok = lg.scan()
        if ok:
            self.post_ui(("status", "lg", "objetivo: " + lg._handle_name, "ok"))
            self._log("lg", "ahora se escribe solo en %s" % lg._handle_name)
        else:
            msg = lg.last_error or "sin DDC/CI"
            self.post_ui(("status", "lg", msg, "error"))
            self._log("lg", msg)
        cfg.save(self.conf)

    def _lg_diagnose(self):
        from .integrations import lg as lgmod

        def work():
            self._log("lg", "— diagnóstico DDC/CI —")
            for line in lgmod.diagnose(self.conf["lg"].get("match", "")):
                self._log("lg", line)
            ok = self.integrations["lg"].scan()
            self.post_ui(("status", "lg",
                          "DDC/CI disponible" if ok else "SIN DDC/CI",
                          "ok" if ok else "error"))
        threading.Thread(target=work, daemon=True, name="lg-diag").start()

    def _save_calib_report(self, report, reads):
        from .integrations import lg as lgmod
        try:
            path = cfg.DATA_DIR / "lg_calibracion.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(report))
                fh.write("\n\n== lecturas completas ==\n")
                for tag, snap in reads.items():
                    fh.write("[%s] %d controles\n" % (tag, len(snap)))
                    for code in sorted(snap):
                        cur, mx, typ = snap[code]
                        fh.write("   0x%02X %-18s cur=%-8s max=%s\n"
                                 % (code, lgmod.VCP_NAMES.get(code, "?"),
                                    cur, mx))
            self._log("lg", "informe guardado en %s" % path)
        except Exception as exc:
            self._log("lg", "no se pudo guardar el informe: %r" % exc)

    def _lg_calibrate(self):
        from .integrations import lg as lgmod

        dlg = tk.Toplevel(self)
        dlg.title("Calibrar modos de la LG")
        dlg.configure(bg=BG)
        dlg.geometry("660x540")
        txt = tk.Text(dlg, bg=BG2, fg=FG, relief="flat", font=("Consolas", 9),
                      wrap="word")
        txt.pack(fill="both", expand=True, padx=10, pady=(10, 6))

        def add(line):
            txt.insert("end", line + "\n")
            txt.see("end")

        # Códigos que NUNCA se usan para calibrar: escribir en ellos apaga
        # la pantalla, cambia de entrada o es un registro transitorio.
        dangerous = {0x10, 0x12, 0x60, 0x62, 0x87}
        self._calib = {"add": add, "reads": {}, "busy": False}
        dlg.bind("<Destroy>", lambda _e: setattr(self, "_calib", None))

        def do_read(tag):
            calib = getattr(self, "_calib", None)
            if calib is None:
                return False
            if calib["busy"]:
                add("  esperando a que termine la lectura anterior…")
                return False
            l = self.integrations["lg"]
            if not l.available():
                add("SIN DDC/CI en la pantalla seleccionada.")
                add("→ En el OSD de la LG: Sistema → DDC/CI = ON")
                add("→ Desactiva HDR en Windows para esa pantalla")
                add("→ Conecta el cable directamente a la GPU")
                add("→ Que la pantalla esté encendida (no en reposo)")
                add("Vuelve a «Diagnosticar DDC/CI» y reintenta.")
                return False
            calib["busy"] = True
            add("%s: barriendo los 256 códigos VCP (≈16 s)…" % tag)

            def work():
                try:
                    snap = l.full_snapshot(
                        progress=lambda c: self.post_ui(
                            ("calib", "    … 0x%02X" % c)))
                except Exception as exc:
                    snap = {}
                    self.post_ui(("calib", "    error: %r" % exc))
                self.post_ui(("calib_done", tag, snap))

            threading.Thread(target=work, daemon=True, name="lg-read").start()
            return True

        def finish():
            reads = dict((getattr(self, "_calib", None) or {}).get("reads", {}))
            if len(reads) < 2:
                add("Faltan lecturas (mínimo 2).")
                return
            tags = list(reads)
            base = reads[tags[0]]
            cands = []
            for code, (cur, mx, _t) in base.items():
                if code in dangerous:
                    continue
                if mx is None or mx > 255:
                    continue            # valores de color (65535): ruido
                vals = [reads[t].get(code, (None, None, None))[0] for t in tags]
                if None in vals or len(set(vals)) != len(vals):
                    continue            # no cambió entre modos
                if max(vals) > mx:
                    continue
                score = (2 if mx <= 32 else 0) + (1 if len(set(vals)) == 3
                                                  else 0)
                cands.append((score, mx, code, vals))
            # Informe completo: qué ha cambiado realmente el OSD. Se guarda
            # en disco para poder mirarlo sin reproducir la calibración.
            report = ["Calibración LG %s" % time.strftime("%Y-%m-%d %H:%M:%S")]
            add("")
            add("DIFERENCIAS ENTRE LECTURAS")
            any_diff = False
            for i in range(len(tags) - 1):
                a, b = reads[tags[i]], reads[tags[i + 1]]
                head = "  %s -> %s" % (tags[i], tags[i + 1])
                add(head)
                report.append(head)
                for code in sorted(set(a) | set(b)):
                    if code in dangerous:
                        continue
                    va = a.get(code, (None,))[0]
                    vb = b.get(code, (None,))[0]
                    if va != vb:
                        any_diff = True
                        line = ("      0x%02X %-18s %s -> %s"
                                % (code, lgmod.VCP_NAMES.get(code, "?"),
                                   va, vb))
                        add(line)
                        report.append(line)
            if not any_diff:
                add("      NINGUNO: cambiar el modo en el OSD no ha")
                add("      movido ningún control DDC.")
                report.append("NINGUNO")
            self._save_calib_report(report, reads)

            if not found_check(cands, add, any_diff):
                return
            cands.sort(key=lambda c: (-c[0], c[1]))
            add("")
            add("CANDIDATOS (mejor primero):")
            for score, mx, code, vals in cands[:5]:
                add("   0x%02X  %-18s max=%-4s %s"
                    % (code, lgmod.VCP_NAMES.get(code, "?"), mx,
                       " / ".join(str(v) for v in vals)))
            score, mx, code, vals = cands[0]
            add("")
            add("ELEGIDO: VCP 0x%02X (%s)"
                % (code, lgmod.VCP_NAMES.get(code, "?")))
            add("  valores: %s" % " / ".join(str(v) for v in vals))
            n = len(vals)
            names = (["Gamer 1", "Gamer 2", "Vivid"]
                     + ["Modo %d" % (i + 4) for i in range(n)])[:n]
            self.conf["lg"]["code"] = code
            self.conf["lg"]["modes"] = [int(v) for v in vals]
            self.conf["lg"]["index"] = 0
            self.conf["lg"]["names"] = names
            cfg.save(self.conf)
            self.integrations["lg"].conf = self.conf["lg"]
            self.integrations["lg"].index = 0
            add("")
            add("GUARDADO. Pulsa «Siguiente modo» en el panel para ciclar.")
            self.var_lg_mode.set(self.integrations["lg"].current_name())

        def found_check(cands, add, any_diff=False):
            if cands:
                return True
            add("")
            if any_diff:
                add("Hay controles que cambian, pero ninguno sirve como")
                add("selector de modo (o está en la lista de peligrosos:")
                add("brillo, contraste, entrada, energía).")
                add("Mira lg_calibracion.txt y dime qué código cambió.")
            else:
                add("No aparece ningún control distinto entre los modos.")
                add("Comprueba en el OSD que el modo cambia de verdad y "
                    "repite las tres lecturas.")
            return False

        add("CALIBRACIÓN GUIADA — Gamer 1 / Gamer 2 / Vivid")
        add("")
        add("Voy a leer los 256 controles DDC tres veces, una por modo.")
        add("Tú solo cambias el modo en el OSD del monitor.")
        add("")
        add("PASO 1 de 3: pon GAMER 1 en el OSD de la LG.")
        add("")
        add("No se leen brillo/contraste/entrada/energía a propósito:")
        add("escribir ahí podría apagar la pantalla o cambiar de entrada.")
        add("")

        step = {"i": 0}
        names = ["GAMER 1", "GAMER 2", "VIVID"]
        tags = ["g1", "g2", "vivid"]

        def after_read():
            calib = getattr(self, "_calib", None)
            if calib is None:
                return
            tag = tags[max(0, step["i"])]
            snap = calib["reads"].get(tag) or {}
            # Una lectura con pocos controles = DDC inestable en ese
            # instante (reposo, HDR…): NO se avanza, se repite el paso.
            if len(snap) < 30:
                add("  ⚠ solo %d controles: la lectura no es fiable."
                    % len(snap))
                add("  Repite el mismo paso (pantalla despierta, "
                    "DDC/CI ON, HDR OFF).")
                add("")
                calib["reads"].pop(tag, None)
                btn.configure(text="Repetir «%s»" % names[step["i"]],
                              command=advance)
                return
            step["i"] += 1
            if step["i"] >= len(names):
                add("¡Las tres lecturas hechas!")
                add("")
                btn.configure(text="Calcular y guardar", command=finish)
            else:
                add("PASO %d de 3: cambia ahora en el OSD a %s."
                    % (step["i"] + 1, names[step["i"]]))
                add("")
                btn.configure(text="Ya estoy en %s · Leer" % names[step["i"]],
                              command=advance)

        def advance():
            calib = getattr(self, "_calib", None)
            if calib is None or step["i"] >= len(tags):
                return
            if do_read(tags[step["i"]]):
                calib["next"] = after_read

        b = tk.Frame(dlg, bg=BG)
        b.pack(fill="x", padx=10, pady=(0, 10))
        btn = self._btn(b, "Ya estoy en GAMER 1 · Leer", advance)
        btn.pack(side="left")

    # ------------------------------------------------------------- edición
    def _edit_key(self, n):
        entry = dict(self.conf["keys"].get(str(n), {}))
        atype, avalue = self._split_action(entry.get("action", "none"))

        dlg = tk.Toplevel(self)
        dlg.title("Tecla %d" % n)
        dlg.configure(bg=BG)
        dlg.resizable(False, False)
        dlg.transient(self)

        body = tk.Frame(dlg, bg=BG)
        body.pack(padx=18, pady=16)

        tk.Label(body, text="Acción", bg=BG, fg=FG).grid(
            row=0, column=0, sticky="w", pady=5)
        vtype = tk.StringVar(value=atype)
        ttk.Combobox(body, textvariable=vtype, state="readonly", width=22,
                     values=["none", "panel", "key", "combo", "media"]).grid(
            row=0, column=1, sticky="w", padx=10)

        tk.Label(body, text="Valor", bg=BG, fg=FG).grid(
            row=1, column=0, sticky="w", pady=5)
        vval = tk.StringVar(value=avalue)
        ttk.Entry(body, textvariable=vval, width=26).grid(
            row=1, column=1, sticky="w", padx=10)
        tk.Label(body, text="p. ej. F13 · CTRL+S · PLAY_PAUSE", bg=BG,
                 fg=FG_DIM, font=("Segoe UI", 8)).grid(
            row=2, column=1, sticky="w", padx=10)

        tk.Label(body, text="Propietario", bg=BG, fg=FG).grid(
            row=3, column=0, sticky="w", pady=8)
        vowner = tk.StringVar(value=entry.get("owner") or "")
        ttk.Combobox(body, textvariable=vowner, width=24,
                     values=[""] + [k for k in cfg.OWNERS if k]).grid(
            row=3, column=1, sticky="w", padx=10)
        tk.Label(body, text="vacío = tecla suelta; si eliges una integración "
                            "el LED la sigue", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 8)).grid(row=4, column=1, sticky="w",
                                            padx=10)

        crow = tk.Frame(body, bg=BG)
        crow.grid(row=5, column=0, columnspan=2, sticky="w", pady=12)
        tk.Label(crow, text="Color de reposo", bg=BG, fg=FG).pack(side="left")
        holder = {"color": entry.get("color", "#000000")}
        sw = tk.Button(crow, width=6, bg=holder["color"], relief="flat", bd=0,
                       cursor="hand2", command=lambda: pick())
        sw.pack(side="left", padx=10)

        def pick():
            c = colorchooser.askcolor(holder["color"], parent=dlg)
            if c and c[1]:
                holder["color"] = c[1]
                sw.configure(bg=c[1], fg=on_color(cfg.hex_to_rgb(c[1])))

        def ok():
            self._hide_key_tip()
            t, v = vtype.get(), vval.get().strip().upper()
            if t in ("none", "panel"):
                new_action = t
            elif t == "key":
                new_action = "key:" + v
            elif t == "combo":
                new_action = "combo:" + v
            else:
                new_action = "media:" + v
            entry.update({"action": new_action,
                          "owner": vowner.get() or None,
                          "color": holder["color"]})
            self.conf["keys"][str(n)] = entry
            rgb = cfg.hex_to_rgb(holder["color"])
            self._paint_key(n, rgb, "solid")
            self.key_widgets[n].configure(text=self._key_short(n))
            self.link.set_action(n, new_action, entry.get("owner") or "")
            cfg.save(self.conf)
            dlg.destroy()

        btns = tk.Frame(body, bg=BG)
        btns.grid(row=6, column=0, columnspan=2, pady=(6, 0))
        self._btn(btns, "Aceptar", ok).pack(side="left", padx=(0, 6))
        self._btn(btns, "Cancelar", dlg.destroy).pack(side="left")

    @staticmethod
    def _split_action(action):
        if action in ("none", "panel"):
            return action, ""
        if ":" in action:
            t, v = action.split(":", 1)
            return t, v
        return "none", ""

    # --------------------------------------------------------------- varios
    def run(self):
        self.mainloop()

    def _on_close(self):
        if messagebox.askokcancel("Salir",
                                  "¿Cerrar Keybow Desk?\n"
                                  "Las integraciones dejan de funcionar."):
            self._shutdown()

    def _shutdown(self):
        # Solo se persisten brillo y la altura del registro: guardar el
        # config completo aquí revierte los cambios hechos en el fichero
        # mientras corría otra instancia (es lo que devolvió el color de
        # Spotify a verde).
        try:
            cfg.save_fields({"brightness": int(self.var_bright.get()),
                             "log_height": int(
                                 getattr(self, "_log_h", 150))})
        except Exception:
            pass
        for integ in self.integrations.values():
            try:
                integ.shutdown()
            except Exception:
                pass
        # al cerrar, el teclado se queda A OSCURAS (no a media luz de la
        # última hora): se reenciende solo al volver a abrir la app, que
        # vuelca el estado con _initial_push
        try:
            self.link.all_off()
            time.sleep(0.4)              # a que el hilo serie lo envíe
        except Exception:
            pass
        try:
            self.link.stop()
        except Exception:
            pass
        self.destroy()
