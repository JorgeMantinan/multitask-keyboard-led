"""Botón: abre todos los proyectos en VS Code con su terminal en OpenCode.

1. `code --new-window <carpeta>` por cada proyecto (los slots de OpenCode si
   están asignados; si no, los proyectos ordenados por última actividad).
2. En cada ventana: foco → paleta de comandos (`Ctrl+Shift+P`) →
   `Terminal: Create New Terminal` → `opencode --continue`.

Se usa la paleta y no el atajo Ctrl+Shift+backtick porque la distribución
del teclado puede no tener la tecla de acento grave (por ejemplo en
español) y además evita depender del idioma de VS Code.

`opencode --continue` es exactamente "la última sesión": hace lo mismo que
`/sessions` + elegir la primera, pero sin navegación frágil.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import threading
import time
from ctypes import wintypes

from .base import Integration

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_RETURN = 0x0D
VK_KEY_P = 0x50
VK_ESCAPE = 0x1B
VK_KEY_I = 0x49
VK_KEY_U = 0x55
VK_KEY_Y = 0x59
VK_KEY_Q = 0x51

# Atajos propios, definidos en %APPDATA%\Code\User\keybindings.json.
#
# OJO con Ctrl+Alt+*: en el teclado del usuario Ctrl+Alt = AltGr, así que
# `Ctrl+Alt+T` llegaba a VS Code como el CARÁCTER «þ» SIN modificadores
# (el log decía `code: KeyT, key: þ`) y el atajo nunca casaba: por eso
# se escribía «þopencode» en la consola. Con Ctrl+Shift+* llega limpio
# (verificado: `modifiers: [ctrl,shift], source: user`).
#
# El scancode también hace falta: sin él `event.code` viene vacío y VS
# Code resolvía a medias (ver _key).
ATAJO_KILL = (VK_CONTROL, VK_SHIFT, VK_KEY_I)   # Kill All Terminals
ATAJO_NEW = (VK_CONTROL, VK_SHIFT, VK_KEY_U)    # Create New Terminal
ATAJO_MAX = (VK_CONTROL, VK_SHIFT, VK_KEY_Y)    # Maximize Secondary Side Bar
ATAJO_FOCUS = (VK_CONTROL, VK_SHIFT, VK_KEY_Q)  # Focus Terminal

KEYBINDINGS = os.path.join(os.environ.get("APPDATA", ""),
                           "Code", "User", "keybindings.json")
COMANDOS_ATAJO = ("workbench.action.terminal.killAll",
                  "workbench.action.terminal.new",
                  "workbench.action.maximizeAuxiliaryBar",
                  "workbench.action.terminal.focus")


def _hay_atajos():
    """¿Está `keybindings.json` con los tres atajos de la app?

    Si se borra o se edita, la app no puede pulsar atajos que nadie
    escucha: se cae a la paleta de comandos (más lenta) y se avisa.
    """
    try:
        with open(KEYBINDINGS, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
        return all(c in txt for c in COMANDOS_ATAJO)
    except Exception:
        return False
KEYEVENTF_KEYUP = 0x0002


def base_name(path):
    """Último componente de una ruta, con / o con \\.

    El selector de carpetas de Tk devuelve rutas con BARRAS INCLINADAS
    (C:/web2026/portafolio) y con split("\\") no hay separador, así que
    «el nombre» salía siendo la ruta entera y ninguna ventana coincidía
    con el título («portafolio - Visual Studio Code»).
    """
    p = (path or "").replace("/", "\\").rstrip("\\")
    return p.split("\\")[-1] if p else ""


def code_argv():
    """Ruta REAL del CLI de VS Code.

    OJO: `shutil.which("code")` ejecutado desde D:\\ devuelve `D:\\code.py`
    (¡el firmware del teclado!) porque PATHEXT incluye .PY, y después
    `Popen(["code", ...])` intenta ejecutar ese .py como programa ->
    «No se puede encontrar el archivo especificado». Por eso se pide la
    extensión de forma explícita y se pasa por cmd.exe.
    """
    bases = []
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        bases.append(os.path.join(local, "Programs", "Microsoft VS Code",
                                  "bin"))
    bases += [r"C:\Program Files\Microsoft VS Code\bin",
              r"C:\Program Files (x86)\Microsoft VS Code\bin"]
    for base in bases:
        for name in ("code.cmd", "code.bat", "code.exe"):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                if path.lower().endswith((".cmd", ".bat")):
                    return ["cmd.exe", "/c", path]
                return [path]
    for ext in (".cmd", ".bat", ".exe"):
        found = shutil.which("code" + ext)
        if found and os.path.isfile(found):
            if ext in (".cmd", ".bat"):
                return ["cmd.exe", "/c", found]
            return [found]
    return None

user32.VkKeyScanW.argtypes = [ctypes.c_wchar]
user32.VkKeyScanW.restype = ctypes.c_short
user32.EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowTextW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT,
                                         ctypes.c_void_p, wintypes.UINT]

HWND_TOP = 0
SWP_SHOWWINDOW = 0x0040
SW_MAXIMIZE = 3
SW_SHOWNORMAL = 1
SPI_GETWORKAREA = 0x0030


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class MONITORINFOEXW(ctypes.Structure):
    """Igual que MONITORINFO pero añadiendo szDevice (\\\\.\\DISPLAY1).

    GetMonitorInfoW lo rellena si cbSize es el del EX, y con ese nombre se
    puede preguntar a EnumDisplayDevices qué monitor es (por EDID).
    """
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128),
                ("DeviceKey", wintypes.WCHAR * 128)]


def monitor_model(device):
    """Modelo EDID del monitor, p. ej. 'BNQ7F32' o 'GSM7766'.

    `device` es el nombre de `MONITORINFOEXW.szDevice` (\\\\.\\DISPLAY1).
    Devuelve "" si no se puede averiguar.
    """
    if not device:
        return ""
    dd = DISPLAY_DEVICEW()
    dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
    if not user32.EnumDisplayDevicesW(device, 0, ctypes.byref(dd), 0):
        return ""
    # DeviceID = MONITOR\BNQ7F32\{4d36e96e-...}\0001
    parts = (dd.DeviceID or "").split("\\")
    return parts[1].upper() if len(parts) > 1 else ""


def malla_rects(x, y, w, h, n, modelo=""):
    """Rectángulos de `n` ventanas dentro del área (x, y, w, h).

    La malla depende de LA PANTALLA —el mismo criterio que ya usaba la
    tecla *Mover*—:

      * BenQ (1920x1080 o modelo BNQ*): SIEMPRE 2x2 y las ventanas de
        más se colocan ENCIMA de las primeras (`i % 4`) para no perder
        filas;
      * LG (2560x1440): 3 columnas con 6 o menos ventanas; 4 columnas
        con 7 u 8.

    Además 1 ventana = pantalla completa y 2 = mitad arriba/abajo.

    Devuelve `(rects, cols, rows)`.

    OJO: esto vivía SOLO en `_plan_move` (la tecla *Mover*); al ABRIR
    los proyectos se usaba un 2x2 fijo y en la LG salían cuatro huecos
    en vez de rellenar la pantalla.
    """
    if n <= 1:
        return [(x, y, w, h)], 1, 1
    if n == 2:
        # DOS ventanas: en VERTICAL (una al lado de otra), no en
        # horizontal. Antes se partían en dos bandas de ancho completo
        # una encima de otra (corte horizontal) y quedaban muy bajas:
        # con el corte vertical cada ventana es alta y se aprovecha
        # mejor la pantalla. Vale para AMBAS pantallas (LG y BenQ).
        ancho = int(round(w / 2))
        return ([(x, y, ancho, h), (x + ancho, y, w - ancho, h)], 2, 1)
    pequena = modelo.startswith("BNQ") or w <= 1920
    if pequena:
        cols, rows = 2, 2
        celdas = 4                    # las de más i % 4 -> solapadas
    else:
        cols = 3 if n <= 6 else 4
        rows = -(-n // cols)          # techo
        celdas = cols * rows
    cw, ch = w / cols, h / rows
    rects = []
    for i in range(n):
        r, c = divmod(i % celdas, cols)
        # bordes calculados como diferencias: la última columna/fila
        # no se sale del monitor por el redondeo
        rx = int(round(x + c * cw))
        ry = int(round(y + r * ch))
        rw = int(round(x + (c + 1) * cw)) - rx
        rh = int(round(y + (r + 1) * ch)) - ry
        rects.append((rx, ry, rw, rh))
    return rects, cols, rows

_WNDENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, ctypes.c_void_p)

_MONITORENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HMONITOR,
                                      wintypes.HDC,
                                      ctypes.POINTER(wintypes.RECT),
                                      wintypes.LPARAM)


def list_monitors():
    """[(mon_left, work_x, work_y, work_w, work_h, device)] de cada pantalla.

    `mon_left` es la X del monitor (para saber EN CUÁL está una ventana),
    el resto es su área útil `rcWork` (sin barra de tareas), que es lo
    que se usa para repartir las ventanas, y `device` (\\\\.\\DISPLAY1) sirve
    para identificar el modelo con `monitor_model()`.
    """
    out = []

    def cb(hmon, _hdc, _rect, _lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m, w = mi.rcMonitor, mi.rcWork
            out.append((m.left, w.left, w.top,
                        w.right - w.left, w.bottom - w.top,
                        mi.szDevice))
        return True

    user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(cb), 0)
    return out

ROOTS = {r"c:\\", r"d:\\", r"c:\users\jorge", r"c:\windows",
         r"c:\windows\system32", r"c:\web2026"}


def find_window(name):
    """Ventana visible cuyo título contenga `name` (cualquier app).

    Se busca en TODAS las ventanas y no solo en las de VS Code porque la
    sesión puede estar corriendo en Windows Terminal, PowerShell, etc.
    """
    if not name:
        return None
    low = name.lower()
    best, best_score = None, -1
    for hwnd, title in _all_windows():
        t = title.lower()
        if low not in t:
            continue
        score = 0
        if "visual studio code" in t:
            score += 3
        if "opencode" in t:
            score += 2
        if any(x in t for x in ("terminal", "powershell", "cmd", "wt")):
            score += 1
        if score > best_score:
            best, best_score = hwnd, score
    return best


def _all_windows():
    """[(hwnd, título)] de todas las ventanas visibles con título."""
    out = []

    def cb(hwnd, _lp):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                title = buf.value.strip()
                if title:
                    out.append((hwnd, title))
        except Exception:
            pass
        return True

    user32.EnumWindows(_WNDENUM(cb), 0)
    return out


def vscode_titles():
    """Nombres de carpeta de las ventanas de VS Code visibles.

    Devuelve un conjunto en minúsculas y SIN el sufijo «- Visual Studio
    Code». Si el título lleva un fichero delante («archivo.ts - carpeta -
    Visual Studio Code») se devuelven TODOS los segmentos, para que
    coincida cualquiera de los dos.

    Se usa para saber qué proyectos están «abiertos»: la API de OpenCode
    solo informa de las sesiones que están EJECUTANDO, así que los
    proyectos abiertos en reposo no aparecen en ningún botón.
    """
    out = set()
    for _hwnd, title in _all_windows():
        if "visual studio code" not in title.lower():
            continue
        for seg in title.split(" - "):
            s = seg.strip()
            if s and s.lower() != "visual studio code":
                out.add(s.lower())
    return out


class VSCode(Integration):
    name = "vsc"
    label = "Abrir en VS Code"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self.busy = False
        self.last_result = ""
        self._gen_max = 0        # «generación» del maximize en 2º plano

    # ------------------------------------------------------------ utilidades
    @staticmethod
    def _key(vk, down=True):
        """Pulsa una tecla con SU SCANCOD.

        Con `bScan = 0` Chromium recibe el evento sin código físico
        (`event.code` vacío) y eso lo traga todo:

          * `Ctrl+Shift+P` se resolvía por casualidad (por `keyCode`),
          * `Ctrl+Alt+T` llegaba como **carácter AltGr** -> el terminal
            escribía «þ» y después nuestro «opencode» (el «þopencode»),
          * `Ctrl+Shift+K` ni siquiera se llegaba a recibir.

        El log de VS Code lo decía claro:
        `Received keydown event - modifiers: [ctrl,shift], code: , …`.
        Con el scancode real, `code` = «KeyT» y el atajo casa siempre.
        """
        scan = user32.MapVirtualKeyW(vk, 0)
        user32.keybd_event(vk, scan, 0 if down else KEYEVENTF_KEYUP, 0)
        time.sleep(0.012)

    @classmethod
    def _hotkey(cls, *vks):
        for vk in vks:
            cls._key(vk, True)
        for vk in reversed(vks):
            cls._key(vk, False)
        time.sleep(0.35)

    @classmethod
    def _type(cls, text):
        for ch in text:
            # VkKeyScanW tiene argtypes=[c_wchar]: hay que pasar el
            # CARÁCTER, no su código (ord(ch) lanza ArgumentError y mataba
            # el hilo antes de escribir ni una letra).
            r = user32.VkKeyScanW(ch)
            if r == -1:
                continue
            vk = r & 0xFF
            shift = (r >> 8) & 0xFF
            mods = []
            if shift & 1:
                mods.append(VK_SHIFT)
            if shift & 2:
                mods.append(VK_CONTROL)
            if shift & 4:
                mods.append(0x12)          # ALT
            for m in mods:
                cls._key(m, True)
            cls._key(vk, True)
            cls._key(vk, False)
            for m in reversed(mods):
                cls._key(m, False)
            time.sleep(0.012)

    @classmethod
    def _enter(cls):
        cls._key(VK_RETURN, True)
        cls._key(VK_RETURN, False)

    @staticmethod
    def _windows():
        """[(hwnd, titulo)] de las ventanas de VS Code visibles.

        OJO: la clase `Chrome_WidgetWin_1` es la de TODO lo que usa
        Chromium — Chrome, Discord… —, no solo de VS Code. Sin filtrar
        por el título, «Una sola terminal» podía intentar arreglar una
        pestaña del navegador que llevara el nombre de una carpeta.
        """
        out = []

        def cb(hwnd, _lp):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                cls_buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls_buf, 256)
                if cls_buf.value == "Chrome_WidgetWin_1" and buf.value:
                    if "visual studio code" in buf.value.lower():
                        out.append((hwnd, buf.value))
            return True

        user32.EnumWindows(_WNDENUM(cb), 0)
        return out

    @staticmethod
    def _focus(hwnd):
        """Lleva el foco a la ventana y VERIFICA que lo consiga.

        Windows solo deja robar el foco a quien ha recibido **input
        reciente** del usuario. Al pulsar una tecla del Keybow la entrada
        es HID (no de ratón ni de teclado del sistema), así que
        `SetForegroundWindow` fallaba SIEMPRE: en el registro salían los
        7 «PASO 1: no se pudo mantener el foco» y **ninguna ventana
        ejecutaba el comando**.

        El truco: si el primer intento falla, se pulsa ALT (eso concede
        el derecho a este proceso) y se reintenta.
        """
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            time.sleep(0.3)
        for intento in range(2):
            fg = user32.GetForegroundWindow()
            if fg == hwnd:
                return True
            cur = kernel32.GetCurrentThreadId()
            fg_tid = user32.GetWindowThreadProcessId(fg, None)
            if fg_tid and cur != fg_tid:
                user32.AttachThreadInput(cur, fg_tid, True)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.25)
            if fg_tid and cur != fg_tid:
                user32.AttachThreadInput(cur, fg_tid, False)
            if user32.GetForegroundWindow() == hwnd:
                return True
            if intento == 0:
                # ALT concede a este proceso el derecho a poner el foco
                user32.keybd_event(0x12, 0, 0, 0)     # ALT abajo
                user32.keybd_event(0x12, 0, 2, 0)     # ALT arriba
                time.sleep(0.3)
        return False

    # ------------------------------------------------------------------ API
    def _folders(self):
        wanted = int(self.conf.get("max_windows", 8))
        # 1) carpetas elegidas a mano en el panel
        configured = [f for f in (self.conf.get("folders") or []) if f]
        if configured:
            return configured[:wanted]
        # 2) proyectos de OpenCode
        oc = getattr(self.app, "integrations", {}).get("opencode")
        projects = list(getattr(oc, "projects", None) or [])
        if not projects and oc is not None:
            # OpenCode puede no haber terminado de descubrirse todavía
            if not oc.base:
                oc.discover()
            oc.fetch_projects()
            projects = list(oc.projects or [])
        if not projects:
            return []

        wanted = int(self.conf.get("max_windows", 8))
        ordered = []
        slots = (self.app.conf.get("opencode", {}).get("slots") or [])
        by_id = {p.get("id"): p for p in projects}
        for pid in slots:
            p = by_id.get(pid)
            if p and p.get("canonical"):
                ordered.append(p)

        if len(ordered) < wanted:
            rest = sorted(projects,
                          key=lambda p: (p.get("time") or {}).get("active", 0),
                          reverse=True)
            for p in rest:
                if len(ordered) >= wanted:
                    break
                if p in ordered:
                    continue
                path = (p.get("canonical") or "").rstrip("\\/")
                if not path:
                    continue
                if path.lower().rstrip("\\") in ROOTS:
                    continue
                if p.get("vcs") != "git" and path.lower() not in \
                        [x.lower() for x in ROOTS if x != r"c:\web2026"]:
                    # sin git solo aceptamos si está bajo C:\web2026
                    if not path.lower().startswith(r"c:\web2026"):
                        continue
                ordered.append(p)
        return [p["canonical"] for p in ordered[:wanted]]

    def open_all(self):
        if self.busy:
            self.log("ya hay una apertura en curso")
            return
        argv = code_argv()
        if argv is None:
            self.status("no se encontró el CLI de VS Code", "error")
            self.log("instala VS Code o márcalo en 'Add to PATH'")
            return
        folders = [f.replace("/", "\\") for f in self._folders()
                   if os.path.isdir(f)][:8]
        if not folders:
            self.status("sin carpetas que abrir", "warn")
            self.log("ninguna de las carpetas configuradas existe en disco")
            return
        self._open(argv, folders)

    def _open(self, argv, folders):
        """El camino común de apertura: `code --new-window` por carpeta,
        malla en pantalla, terminal y comando en cada ventana.

        Es lo que hacía `open_all` al final; se separa para poder reusarlo
        desde `open_missing` sin duplicar la lógica.

        NUNCA se abre la unidad del teclado (CIRCUITPY): cualquier fichero
        escrito ahí hace que CircuitPython recargue el firmware (BOOT),
        y con él se apagan los LED — se perdían los parpadeos de
        «TERMINADO» (P4) 3 s después de abrirse su terminal en `D:\\`.
        """
        # la carpeta puede venir con / o con \ y con la unidad en
        # cualquiera de las dos formas (D:, D:\, d:/…)
        drive = os.path.splitdrive(
            (getattr(self.app, "drive", None) or "").replace("/", "\\"))[0]
        if drive:
            d = drive.lower()
            fuera = [f for f in folders
                     if os.path.splitdrive(f.replace("/", "\\"))[0]
                     .lower() == d]
            if fuera:
                self.log("%s es la unidad del teclado (CIRCUITPY): no se "
                         "abre VS Code ahí, recargaría el firmware"
                         % ", ".join(base_name(f) for f in fuera))
                folders = [f for f in folders if f not in fuera]
        if not folders:
            self.log("no queda ninguna carpeta que abrir")
            return False
        self.busy = True
        self.status("abriendo %d ventanas…" % len(folders), "busy")
        self.log("VS Code: " + ", ".join(base_name(f) for f in folders))
        try:
            self._do_open(argv, folders)
        finally:
            self.busy = False
        return True

    def _folders_lista_arriba(self):
        """Carpetas de la lista de ARRIBO del panel (los 8 slots P1..P8).

        A propósito NO usa `_folders()`: esa es la lista del botón
        «Abrir todo en VS Code» (carpetas configuradas a mano en su
        tarjeta + relleno por actividad reciente). «Recargar proyectos»
        debe abrir lo que se ve en las filas de OpenCode, de arriba.
        """
        oc = getattr(self.app, "integrations", {}).get("opencode")
        if oc is None or not hasattr(oc, "slot_folders"):
            return []
        try:
            return [f for f in oc.slot_folders() if os.path.isdir(f)][:8]
        except Exception as exc:
            self.log("no se pudieron leer los proyectos de la lista: %r"
                     % exc)
            return []

    def open_missing(self):
        """Abre SOLO las carpetas de la lista de arriba sin ventana.

        Es lo que hace «Recargar proyectos»: toma los proyectos de las
        filas P1..P8 del panel y, si VS Code no está abierto con alguno,
        lo abre por el MISMO camino que el botón de VS Code (malla +
        terminal + `opencode --continue`).

        Las ventanas que ya existen no se tocan: no se duplican y `_do_open`
        ignora las que había antes de lanzar nada, así que no se les vuelve
        a teclear la macro del terminal.
        """
        if self.busy:
            self.log("ya hay una apertura en curso")
            return False
        folders = self._folders_lista_arriba()
        if not folders:
            self.log("la lista de arriba está vacía: no hay proyectos "
                     "que abrir en VS Code")
            return False
        try:
            abiertos = vscode_titles()
        except Exception:
            abiertos = set()
        faltan = [f for f in folders
                  if base_name(f).lower() not in abiertos]
        if not faltan:
            self.log("VS Code ya está abierto con los %d proyectos de la "
                     "lista de arriba" % len(folders))
            return False
        argv = code_argv()
        if argv is None:
            self.status("no se encontró el CLI de VS Code", "error")
            self.log("instala VS Code o márcalo en 'Add to PATH'")
            return False
        self.log("VS Code no estaba abierto con %d/%d proyecto(s) de la "
                 "lista de arriba: abriendo…" % (len(faltan), len(folders)))
        self._open(argv, faltan)
        return True

    def fix_terminals(self):
        """Deja UNA sola terminal en cada ventana ya abierta.

        Al abrir proyectos, VS Code **restaura** la terminal de la sesión
        anterior y encima creamos la nuestra: quedaban DOS (la vacía +
        la de opencode) y la vacía estorbaba al ampliar el panel. Este
        botón aplica la MISMA macro a las ventanas que ya están abiertas:
        mata todas las terminales y crea una sola con el comando.

        OJO: mata el **cliente TUI**, no la sesión: opencode corre en el
        servicio (`127.0.0.1:28894`) y el terminal nuevo se engancha con
        `opencode --continue`.
        """
        if self.busy:
            self.log("ya hay una operación en curso")
            return False
        command = (self.conf.get("command") or "opencode --continue").strip()
        ventanas = self._windows()
        if not ventanas:
            self.log("no hay ninguna ventana de VS Code abierta")
            return False

        # SOLO las ventanas de los proyectos conocidos: las que el
        # usuario haya abierto a mano para otra cosa no se tocan
        objetivos = set()
        for f in (self._folders_lista_arriba() or []) + (self._folders() or []):
            b = base_name(f).lower()
            if b:
                objetivos.add(b)
        if not objetivos:
            self.log("no pude identificar tus proyectos: se tocan todas "
                     "las ventanas de VS Code")
        elegidas = []
        for hwnd, titulo in ventanas:
            segs = {s.strip().lower() for s in titulo.split(" - ")}
            if not objetivos or (segs & objetivos):
                elegidas.append((hwnd, titulo))
        if not elegidas:
            self.log("ninguna ventana abierta corresponde a un proyecto")
            return False
        if len(elegidas) < len(ventanas):
            self.log("se tocan %d/%d ventanas (las de tus proyectos)"
                     % (len(elegidas), len(ventanas)))

        self.busy = True
        self.status("dejando una terminal en %d ventanas…"
                    % len(elegidas), "busy")
        hechas = 0
        try:
            for hwnd, titulo in elegidas:
                if self.stopped():
                    break
                nombre = next((s.strip() for s in titulo.split(" - ")
                               if s.strip() and s.lower()
                               != "visual studio code"), titulo)
                if not self._ensure_focus(hwnd, nombre, wait=0.4):
                    self.log("sin foco en %s: se salta" % nombre)
                    continue
                time.sleep(0.3)
                try:
                    if not self._atajo(hwnd, nombre, ATAJO_KILL,
                                       "Terminal: Kill All Terminals",
                                       "cerrar las terminales",
                                       espera=0.4):
                        continue
                    time.sleep(0.3)
                    if not self._atajo(hwnd, nombre, ATAJO_NEW,
                                       "Terminal: Create New Terminal",
                                       "terminal nueva", espera=0.3,
                                       limpiar=False):
                        continue
                    time.sleep(1.6)
                    if command:
                        # foco en LA TERMINAL (no en el editor): si no,
                        # el comando se escribiría en el fichero y la
                        # consola se quedaría en PowerShell
                        if not self._atajo(hwnd, nombre, ATAJO_FOCUS,
                                           "Terminal: Focus Terminal",
                                           "el foco de la terminal",
                                           espera=0.3, limpiar=False):
                            self.log("sin terminal en %s, se salta"
                                     % nombre)
                            continue
                        if not self._focused(hwnd):
                            self.log("cancelado en %s: el foco se fue "
                                     "antes del comando" % nombre)
                            continue
                        self._type(command)
                        time.sleep(0.3)
                        if not self._focused(hwnd) and not self._ensure_focus(
                                hwnd, nombre, tries=2, wait=0.25):
                            self.log("sin foco al pulsar Intro en %s"
                                     % nombre)
                            continue
                        self._enter()
                        time.sleep(0.4)
                    hechas += 1
                    self.log("1 terminal en %s" % nombre)
                    self._maximizar_sidebar(hwnd, nombre)
                except Exception as exc:
                    self.log("fallo en %s: %r" % (nombre, exc))
        finally:
            self.busy = False
        self.last_result = "%d/%d ventanas con UNA terminal" \
            % (hechas, len(elegidas))
        self.status(self.last_result, "ok" if hechas else "warn")
        return hechas > 0

    @staticmethod
    def _work_area(hwnd=None):
        """Área útil (sin barra de tareas) del monitor de esa ventana."""
        if hwnd:
            hmon = user32.MonitorFromWindow(hwnd, 2)   # DEFAULTTONEAREST
            if hmon:
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    r = mi.rcWork
                    return r.left, r.top, r.right - r.left, r.bottom - r.top
        r = wintypes.RECT()
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0,
                                        ctypes.byref(r), 0):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
        return None

    @staticmethod
    def _modelo_de(hwnd):
        """Modelo del monitor donde está esa ventana (p. ej. GSM7766)."""
        try:
            hmon = user32.MonitorFromWindow(hwnd, 2)   # DEFAULTTONEAREST
            if not hmon:
                return ""
            mi = MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                return monitor_model(mi.szDevice)
        except Exception:
            return ""
        return ""

    def _apply_layout(self, hwnds):
        """Coloca las ventanas con la malla de SU pantalla (malla_rects).

        Antes se usaba un 2x2 fijo: en la LG salían 4 huecos en vez de
        rellenar (3 columnas con ≤6 ventanas, 4 con 7 u 8), que es lo
        que ya hacía la tecla *Mover*.
        """
        n = len(hwnds)
        if not n:
            return
        area = self._work_area(hwnds[0])
        if not area:
            self.log("no se pudo obtener el área de trabajo")
            return
        x, y, w, h = area
        modelo = self._modelo_de(hwnds[0])
        rects, cols, rows = malla_rects(x, y, w, h, min(n, 8), modelo)
        colocadas = 0
        # Se coloca en orden y con HWND_TOP: cada ventana queda por encima
        # de la anterior, así la capa de más (n > celdas) tapa a la primera.
        for i, hwnd in enumerate(hwnds[:8]):
            if i >= len(rects):
                break
            rx, ry, rw, rh = rects[i]
            try:
                # IMPORTANTE: si la ventana está maximizada, SetWindowPos
                # no la mueve de sitio; hay que restaurarla primero con
                # SW_SHOWNORMAL.
                if user32.IsZoomed(hwnd):
                    user32.ShowWindow(hwnd, SW_SHOWNORMAL)
                user32.SetWindowPos(hwnd, HWND_TOP, rx, ry, rw, rh,
                                    SWP_SHOWWINDOW)
                colocadas += 1
            except Exception as exc:
                self.log("no se pudo colocar la ventana %d: %r" % (i, exc))
        self.log("ventanas colocadas en pantalla: %d/%d (malla %dx%d%s)"
                 % (colocadas, n, cols, rows,
                    " con solape" if n > cols * rows else ""))

    def open_project(self, folder):
        """Muestra la terminal de UN proyecto.

        1. Si ya hay una ventana con ese nombre (VS Code, Windows
           Terminal…), la trae al primer plano.
        2. Si no, la abre con un terminal que ejecuta
           `opencode --continue` = reanuda la última sesión de esa
           carpeta (la que acabó de ejecutar).
        """
        if self.busy:
            self.log("espera: ya hay una apertura en curso")
            return
        folder = (folder or "").replace("/", "\\").rstrip("\\")
        if not folder:
            self.status("ese slot no tiene carpeta asignada", "warn")
            return
        if not os.path.isdir(folder):
            self.status("la carpeta no existe: %s" % folder, "error")
            self.log("carpeta inexistente: %s" % folder)
            return
        name = base_name(folder)

        hwnd = find_window(name)
        if hwnd:
            if VSCode._focus(hwnd):
                self.status("«%s» en primer plano" % name, "ok")
                self.log("ventana existente enfocada para %s" % name)
                return
            self.log("no se pudo enfocar la ventana de %s" % name)

        argv = code_argv()
        if argv is None:
            self.status("no se encontró el CLI de VS Code", "error")
            return
        self.busy = True
        try:
            self._do_open(argv, [folder])
        finally:
            self.busy = False

    @staticmethod
    def _focused(hwnd):
        return user32.GetForegroundWindow() == hwnd

    # ------------------------------------------------- mover entre pantallas
    @staticmethod
    def _monitor_x(hwnd):
        """X del monitor donde está esa ventana (None si no se puede)."""
        hmon = user32.MonitorFromWindow(hwnd, 2)      # DEFAULTTONEAREST
        if not hmon:
            return None
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        return mi.rcMonitor.left

    @staticmethod
    def _project_windows():
        """[(hwnd, nombre)] de las ventanas de VS Code visibles.

        Se filtra por el título porque la clase `Chrome_WidgetWin_1` es
        también la de Chrome/Discord: sin ese filtro se colaría una pestaña
        del navegador y saldría de la malla.
        """
        out = []
        for hwnd, title in _all_windows():
            if "visual studio code" not in title.lower():
                continue
            out.append((hwnd, title.split(" - ")[0].strip()))
        return out

    def _plan_move(self):
        """Calcula el reparto en la OTRA pantalla SIN tocar las ventanas.

        Alterna: si están mayormente en la izquierda, las lleva a la
        derecha (y al revés).

          * LG (2560x1440): malla de 3 columnas (2 filas con 6
            ventanas); con 7 u 8, 4 columnas.
          * BenQ (1920x1080): SIEMPRE 2x2; las ventanas de más van
            encima de las primeras (se solapan) para no perder filas.

        Lanza `ValueError` con el motivo si no se puede.
        """
        wins = self._project_windows()
        if not wins:
            raise ValueError("no hay ventanas de VS Code abiertas")
        mons = sorted(list_monitors(), key=lambda t: t[0])
        if len(mons) < 2:
            raise ValueError("hace falta una segunda pantalla conectada")
        # orden estable: si no, al volver a pulsar las ventanas cambiarían
        # de sitio entre sí y no recordarías cuál era cuál
        wins.sort(key=lambda t: t[1].lower())

        izq, der = mons[0], mons[-1]
        en_izq = sum(1 for h, _n in wins if VSCode._monitor_x(h) == izq[0])
        destino = der if en_izq * 2 >= len(wins) else izq
        _ml, dx, dy, dw, dh, dev = destino

        modelo = monitor_model(dev)
        n = len(wins)
        # misma malla que al abrir (malla_rects): BenQ siempre 2x2 con
        # solape, LG de 3 columnas (4 con 7 u 8)
        rects, cols, rows = malla_rects(dx, dy, dw, dh, n, modelo)
        celdas = cols * rows

        lado = "izquierda" if destino[0] == izq[0] else "derecha"
        malla = "%dx%d%s" % (cols, rows, " con solape" if n > celdas else "")
        return {"wins": wins, "rects": rects, "lado": lado, "modelo": modelo,
                "cols": cols, "rows": rows, "malla": malla,
                "solape": n > celdas, "area": (dx, dy, dw, dh)}

    def move_between_screens(self):
        """Lleva las ventanas de VS Code a la otra pantalla en malla."""
        if self.busy:
            self.log("espera: ya hay una apertura en curso")
            return
        try:
            plan = self._plan_move()
        except ValueError as exc:
            self.status(str(exc), "warn")
            self.log("reorganizar: %s" % exc)
            return
        self.busy = True
        try:
            colocadas = 0
            for i, (hwnd, nombre) in enumerate(plan["wins"]):
                if self.stopped():
                    break
                rx, ry, rw, rh = plan["rects"][i]
                try:
                    # una ventana maximizada no se mueve con SetWindowPos:
                    # hay que restaurarla ANTES (solo si lo está: un
                    # ShowWindow desnecesario rehace el layout de VS Code
                    # y es lento)
                    if user32.IsZoomed(hwnd):
                        user32.ShowWindow(hwnd, SW_SHOWNORMAL)
                    user32.SetWindowPos(hwnd, HWND_TOP, rx, ry, rw, rh,
                                        SWP_SHOWWINDOW)
                    colocadas += 1
                except Exception as exc:
                    self.log("no se pudo mover una ventana: %r" % exc)
            _x, _y, w, h = plan["area"]
            self.log("reorganizadas %d/%d ventanas -> pantalla %s (%s) "
                     "malla %s en %dx%d%s"
                     % (colocadas, len(plan["wins"]), plan["lado"],
                        plan.get("modelo") or "?", plan["malla"], w, h,
                        " · las de más encima de las demás"
                        if plan.get("solape") else ""))
            self.status("ventanas en la pantalla %s · %d/%d"
                        % (plan["lado"], colocadas, len(plan["wins"])), "ok")
        finally:
            # Se libera YA: el maximize va en un hilo aparte. Si se
            # esperara aquí, «Mover» seguiría bloqueado varios segundos
            # (~0,4 s por ventana) con el movimiento ya terminado y
            # saldría «Espera: hay una apertura en curso».
            self.busy = False
        # maximize en 2º plano: se corta solo si empieza otra operación
        # (otra generación), si hay otra apertura en curso o si la app
        # se para
        self._gen_max += 1
        threading.Thread(target=self._maximizar_todo,
                         args=(list(plan["wins"]), self._gen_max),
                         daemon=True, name="vsc-max").start()

    def _maximizar_todo(self, wins, gen):
        """Re-pide el maximize a cada ventana en segundo plano."""
        for hwnd, nombre in wins:
            if self.stopped() or self._gen_max != gen or self.busy:
                return                       # empezó otra cosa: se corta
            try:
                self._maximizar_sidebar(hwnd, nombre)
            except Exception as exc:
                self.log("no se pudo maximizar %s: %r" % (nombre, exc))

    def _ensure_focus(self, hwnd, name, tries=3, wait=0.7):
        """Enfoca y VERIFICA que siga enfocado antes de escribir.

        Sin esta verificación la macro se escribía en otra ventana (o
        directamente no se escribía nada): 2 de 6 ventanas perdían el
        foco entre enfocar y teclear.
        """
        for _ in range(tries):
            if not self._focused(hwnd):
                self._focus(hwnd)
                time.sleep(wait)
            if self._focused(hwnd):
                return True
            time.sleep(0.3)
        self.log("PASO 1: no se pudo mantener el foco en %s" % name)
        return False

    def _maximizar_sidebar(self, hwnd, nombre, espera=0.35):
        """Deja la barra lateral secundaria MAXIMIZADA.

        Se re-aplica DESPUÉS de abrir y DESPUÉS de MOVER: al mover,
        `ShowWindow`/`SetWindowPos` rehacen el layout de la ventana y
        VS Code se olvida del maximize (lo guarda en
        `workbench.auxiliaryBar.wasLastMaximized`).

        Va por el atajo `Ctrl+Alt+M` (keybindings.json): por paleta
        costaba **3,9 s por ventana** —con 7 ventanas, 27 s— y había que
        teclear la consulta.
        """
        try:
            return self._atajo(hwnd, nombre, ATAJO_MAX,
                               "View: Maximize Secondary Side Bar",
                               "el maximize", espera=espera, limpiar=True)
        except Exception as exc:
            self.log("no se pudo maximizar la barra de %s: %r"
                     % (nombre, exc))
            return False

    def _atajo(self, hwnd, name, teclas, consulta, etiqueta,
               espera=0.4, limpiar=True, previo=0.0):
        """Ejecuta un atajo de `keybindings.json` en la ventana de destino.

        Es el camino RÁPIDO (~0,4 s) y el más SEGURO: no se teclea
        ninguna consulta, así que no hay nada que pueda acabar escrito en
        la consola de opencode o en Chrome.

        Si `keybindings.json` no está (fichero borrado o sin nuestros
        comandos), se CAE A LA PALETA con `consulta`: más lenta pero
        funcional. En ese caso se avisa en el registro.
        """
        if not _hay_atajos():
            if not getattr(self, "_sin_atajos_avisado", False):
                self._sin_atajos_avisado = True
                self.log("no encuentro %s: vuelvo a usar la paleta "
                         "(más lenta)" % os.path.basename(KEYBINDINGS))
            return self._palette(hwnd, name, consulta, espera=espera,
                                 limpiar=limpiar)
        # hasta dos intentos: el foco se puede ir porque esté cargando
        # otra ventana de VS Code o porque el usuario haya clicado. Se
        # espera 1,2 s y se reintenta UNA vez; si sigue fuera, se cancela
        # SIN escribir nada (nunca se teclea en la ventana equivocada).
        for intento in range(2):
            enfocada_antes = self._focused(hwnd)
            if not self._ensure_focus(hwnd, name, tries=3, wait=0.3):
                return False
            if not enfocada_antes:
                # VS Code acaba de recibir el foco: si se le pulsa el atajo
                # enseguida lo ignora (en las pruebas se perdía la 1ª
                # pulsación). Se le da un momento para activarse.
                time.sleep(0.3)
                if previo:
                    # además, al poner el foco VS Code restaura su
                    # terminal inicial: hay que esperar a que aparezca
                    # para poder matarla (si no, queda el PowerShell
                    # suelto junto al nuestro)
                    time.sleep(previo)
            self._hotkey(*teclas)
            time.sleep(espera)
            if self._focused(hwnd):
                return True
            if intento == 0:
                self.log("reintento %s en %s: el foco se fue"
                         % (etiqueta, name))
                time.sleep(1.2)
        self.log("cancelado en %s: el foco se fue al pulsar %s"
                 % (name, etiqueta))
        return False

    def _palette(self, hwnd, name, query, espera=0.4, limpiar=True):
        """Paleta de comandos (Ctrl+Shift+P) → `query` → Intro, con el
        foco garantizado en CADA paso.

        El orden de antes estaba al revés: se pulsaba Ctrl+Shift+P y
        DESPUÉS se enfocaba la ventana. Si en ese momento el foco estaba
        en otra parte —la consola donde corre opencode, Chrome—, la paleta
        se abría ALLÍ y la consulta se tecleaba como **texto plano** en la
        ventana de destino: de ahí salía «View: Maximize Secondary Side
        Bar» escrito dentro de la consola.

        Ahora:
          1. el foco va PRIMERO a la ventana de destino;
          2. Ctrl+Shift+P → la paleta se abre en ESA ventana;
          3. se comprueba el foco OTRA VEZ: si se fue, NO se teclea nada
             y se cancela (no se vuelve a robar el foco);
          4. se teclea y, antes del Intro, se comprueba otra vez: si se
             fue, se cancela sin pulsar Intro.

        `limpiar` cierra la paleta con Escape después del Intro (por si
        la consulta no existía y se quedó abierta). Solo se usa en el
        camino de reserva: tras crear una terminal, el Escape iría al
        shell.

        Devuelve False cuando se cancela: el llamante no debe seguir
        escribiendo en esa ventana.
        """
        if not self._ensure_focus(hwnd, name, tries=3, wait=0.3):
            return False
        self._hotkey(VK_CONTROL, VK_SHIFT, VK_KEY_P)
        time.sleep(0.6)                      # a que VS Code abra la paleta
        if not self._focused(hwnd):
            self.log("cancelado en %s: el foco se fue al abrir la paleta"
                     % name)
            return False
        self._type(query)
        time.sleep(espera)
        if not self._focused(hwnd):
            # NO se pulsa Intro: iría a la ventana donde esté ahora el
            # foco. La paleta queda abierta en nuestra ventana y la
            # cierra el próximo clic o la próxima pulsación
            self.log("cancelado en %s: el foco se fue antes del Intro"
                     % name)
            return False
        self._enter()
        if limpiar:
            time.sleep(0.5)
            if self._focused(hwnd):
                self._hotkey(VK_ESCAPE)
                time.sleep(0.15)
        return True

    @staticmethod
    def _launch(argv, folder):
        """Abre `folder` en VS Code SIN ventana de consola.

        `argv[0]` es cmd.exe (code.cmd), y como la app corre SIN consola
        (pythonw), Windows crea una ventana de consola nueva por cada
        carpeta: saltan 6 ventanas y una se queda abierta. Con
        CREATE_NO_WINDOW el hijo no recibe consola y no se ve ninguna.
        """
        subprocess.Popen(argv + ["--new-window", folder],
                         cwd=os.environ.get("TEMP") or None,
                         creationflags=subprocess.CREATE_NO_WINDOW)

    def _do_open(self, argv, folders):
        # Ventanas que YA existen antes de lanzar nada: no se les debe
        # escribir la macro (pertenecen a otra sesión ya abierta).
        antes = {h for h, _ in self._windows()}

        # 1) lanzar las ventanas
        for folder in folders:
            try:
                self._launch(argv, folder)
            except Exception as exc:
                self.log("no se pudo abrir %s: %r" % (folder, exc))
            time.sleep(0.25)

        # 2) esperar a que aparezcan (solo las NUEVAS)
        targets = [base_name(f) for f in folders]
        deadline = time.time() + 30
        found = {}
        while time.time() < deadline and len(found) < len(targets):
            for hwnd, title in self._windows():
                if hwnd in antes:
                    continue
                for t in targets:
                    if t in title and hwnd not in found:
                        found[hwnd] = t
            if len(found) < len(targets):
                time.sleep(0.4)
        descartadas = len(antes) and sum(
            1 for h, t in self._windows()
            if h in antes and any(x in t for x in targets))
        self.log("ventanas localizadas: %d/%d (ignoradas %d que ya "
                 "estaban abiertas)" % (len(found), len(targets),
                                        descartadas))

        # 2b) repartirlas en pantalla según el número de ventanas
        ordered = []
        for t in targets:
            for hwnd, name in found.items():
                if name == t and hwnd not in ordered:
                    ordered.append(hwnd)
        for hwnd in found:
            if hwnd not in ordered:
                ordered.append(hwnd)
        if ordered:
            self._apply_layout(ordered)

        # 2b) UN foco por ventana y UNA espera compartida.
        #
        # La terminal «inicial» que VS Code restaura se dispara al PONER
        # EL FOCO en la ventana. Como en el paso 3 se enfocaba y se
        # mataba en el mismo instante, la restauración llegaba DESPUÉS y
        # quedaban DOS terminales: el PowerShell suelto + la nuestra con
        # `opencode --continue` (el fallo de «no cierra los powershell»).
        # Aquí se enfoca todo primero, se deja1,5 s a que aparezcan y
        # después sí se mata.
        for hwnd in ordered:
            if self.stopped():
                break
            self._focus(hwnd)
        time.sleep(1.5)

        # 3) terminal + opencode en cada ventana (en el MISMO orden en que
        # se han colocado, para que la ventana maximizada quede detrás)
        command = (self.conf.get("command") or "opencode --continue").strip()
        done = 0
        # Las pausas originales daban ~10 s por ventana. Se recortan a lo
        # justo: lo que más tarda es la creación del terminal.
        time.sleep(0.4)
        for hwnd in ordered:
            if self.stopped():
                break
            name = found.get(hwnd, "?")
            if not self._ensure_focus(hwnd, name, wait=0.4):
                continue
            time.sleep(0.3)
            # 1) se cierran las terminales que VS Code haya restaurado de
            #    la sesión anterior: sin esto la ventana quedaba con DOS
            #    (la vacía de antes + la nueva) y la vacía estorbaba al
            #    ampliar el panel de terminales
            try:
                if not self._atajo(hwnd, name, ATAJO_KILL,
                                   "Terminal: Kill All Terminals",
                                   "cerrar las terminales", espera=0.4,
                                   previo=1.2):
                    continue
                time.sleep(0.3)
            except Exception as exc:
                self.log("PASO 1: fallo cerrando terminales en %s: %r"
                         % (name, exc))
            # 2) terminal NUEVA + comando (una sola por ventana)
            try:
                if not self._atajo(hwnd, name, ATAJO_NEW,
                                   "Terminal: Create New Terminal",
                                   "terminal nueva", espera=0.3,
                                   limpiar=False):
                    continue
                time.sleep(1.6)                # creación del terminal
                if command:
                    # El foco debe estar en LA TERMINAL, no solo en la
                    # ventana: si queda en el editor, el comando se
                    # escribía en el fichero y la consola se quedaba en
                    # PowerShell (lo que pasaba con «designed»).
                    if not self._atajo(hwnd, name, ATAJO_FOCUS,
                                       "Terminal: Focus Terminal",
                                       "el foco de la terminal",
                                       espera=0.3, limpiar=False):
                        self.log("PASO 2: sin terminal en %s, se salta"
                                 % name)
                        continue
                    if not self._focused(hwnd):
                        self.log("PASO 2: cancelado en %s, el foco se fue "
                                 "antes del comando" % name)
                        continue
                    self._type(command)
                    time.sleep(0.3)
                    # si el foco se fue mientras se tecleaba, se recupera
                    # y se pulsa Intro AQUÍ: el texto ya está en la
                    # terminal, solo faltaba ejecutarlo
                    if not self._focused(hwnd) and not self._ensure_focus(
                            hwnd, name, tries=2, wait=0.25):
                        self.log("PASO 2: sin foco al pulsar Intro en %s"
                                 % name)
                        continue
                    self._enter()
                    time.sleep(0.4)
            except Exception as exc:
                # un fallo en una ventana no debe matar el hilo entero
                self.log("PASO 2: fallo escribiendo en %s: %r" % (name, exc))
                continue
            done += 1
            self.log("PASO 2: terminal + «%s» en %s" % (command, name))
            # la barra secundaria, maximizada también en esta ventana
            self._maximizar_sidebar(hwnd, name)
        self.last_result = "%d/%d ventanas con terminal" % (done, len(found))
        self.status(self.last_result, "ok" if done else "warn")
        if done == 0 and found:
            self.log("ninguna ventana aceptó la macro: revisa el foco")

    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        if code_argv() is None:
            self.status("VS Code no está instalado/en PATH", "warn")
            return
        while not self.stopped():
            try:
                n = len([f for f in self._folders() if os.path.isdir(f)])
            except Exception:
                n = 0
            if not self.busy:
                self.status("listo · %d proyectos" % n, "ok")
            self.sleep(10)
