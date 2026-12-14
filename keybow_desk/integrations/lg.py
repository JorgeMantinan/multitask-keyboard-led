"""Pantalla LG: DDC/CI desde Windows para ciclar Gamer 1 -> Gamer 2 -> Vivid.

Windows controla los monitores externos con dxva2.dll (DDC/CI sobre la
DisplayPort/HDMI). En esta versión de Windows las funciones exportadas son:

    GetNumberOfPhysicalMonitorsFromHMONITOR
    GetPhysicalMonitorsFromHMONITOR
    GetVCPFeatureAndVCPFeatureReply      (lectura)
    SetVCPFeature                        (escritura)
    GetCapabilitiesStringLength
    DestroyPhysicalMonitor

`GetVCPFeature` y `GetCapabilitiesString` NO están exportadas aquí.

Si `GetPhysicalMonitorsFromHMONITOR` devuelve un handle nulo, Windows está
diciendo que ese display no expone MCCS/DDC: pasa cuando DDC/CI está
apagado en el OSD del monitor o cuando HDR está activo en Windows.
"""
from __future__ import annotations

import ctypes
import re
import threading
import winreg
from ctypes import wintypes

from .base import Integration

user32 = ctypes.WinDLL("user32", use_last_error=True)
dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)


class PHYSICAL_MONITOR(ctypes.Structure):
    _fields_ = [("hPhysicalMonitor", wintypes.HANDLE),
                ("szPhysicalMonitor", wintypes.WCHAR * 128)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128),
                ("DeviceKey", wintypes.WCHAR * 128)]


user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.EnumDisplayDevicesW.restype = wintypes.BOOL
user32.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                        ctypes.c_void_p, wintypes.DWORD]
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [
    wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
    wintypes.HMONITOR, wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
dxva2.GetCapabilitiesStringLength.restype = wintypes.DWORD
dxva2.GetCapabilitiesStringLength.argtypes = [wintypes.HANDLE]
dxva2.GetVCPFeatureAndVCPFeatureReply.restype = wintypes.BOOL
dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
    wintypes.HANDLE, ctypes.c_ubyte, ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p]
dxva2.SetVCPFeature.restype = wintypes.BOOL
dxva2.SetVCPFeature.argtypes = [wintypes.HANDLE, ctypes.c_ubyte, wintypes.DWORD]
dxva2.DestroyPhysicalMonitor.restype = wintypes.BOOL
dxva2.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]

_MonEnumProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.LPARAM, wintypes.LPARAM)

VCP_CANDIDATES = [0x10, 0x12, 0x15, 0x16, 0x18, 0x60, 0x62, 0x76, 0x87,
                  0x8C, 0x99, 0xAA, 0xB0, 0xDC, 0xE0, 0xE3, 0xE5, 0xE6,
                  0xF0, 0xF3, 0xF4, 0x14, 0x1A, 0x1C, 0x1E]
VCP_NAMES = {0x10: "Brillo", 0x12: "Contraste",
             0x15: "Game Mode (LG)", 0x16: "Temp. color",
             0x60: "Entrada", 0x62: "Modo energía", 0x76: "Volumen",
             0x87: "Nuevo valor", 0x8C: "Reloj", 0x99: "Sensor luz",
             0xAA: "Estéreo", 0xDC: "Modo de imagen", 0xE0: "Nitidez",
             0xE3: "Overdrive", 0xE5: "Black stabilizer", 0xE6: "Refresh",
             0xF3: "HDR state", 0xF4: "Nivel negro"}


def _err():
    e = ctypes.get_last_error()
    return "%d %s" % (e, ctypes.FormatError(e).strip())


_EDID_NAMES = None


def edid_model_names():
    """{GSM7766: 'LG ULTRAGEAR', BNQ7F32: 'ZOWIE XL LCD'} desde el EDID.

    Windows llama 'Generic PnP Monitor' a la LG porque no cargó driver
    propio; el modelo real está en el EDID del registro.
    """
    global _EDID_NAMES
    if _EDID_NAMES is not None:
        return _EDID_NAMES
    out = {}
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                              r"SYSTEM\CurrentControlSet\Enum\DISPLAY")
    except OSError:
        _EDID_NAMES = out
        return out
    i = 0
    while True:
        try:
            mon = winreg.EnumKey(root, i)
        except OSError:
            break
        i += 1
        try:
            mkey = winreg.OpenKey(root, mon)
        except OSError:
            continue
        j = 0
        while True:
            try:
                inst = winreg.EnumKey(mkey, j)
            except OSError:
                break
            j += 1
            try:
                p = winreg.OpenKey(mkey, inst + r"\Device Parameters")
                edid = winreg.QueryValueEx(p, "EDID")[0]
            except OSError:
                continue
            runs = [m.group().decode("ascii", "ignore").strip()
                    for m in re.finditer(rb"[\x20-\x7e]{5,}", edid)]
            # el modelo lleva espacios y letras; los seriales no
            cands = [r for r in runs if r and " " in r
                     and any(c.isalpha() for c in r)]
            if cands:
                out[mon.upper()] = max(cands, key=len)
        try:
            mkey.Close()
        except Exception:
            pass
    try:
        root.Close()
    except Exception:
        pass
    _EDID_NAMES = out
    return out


def display_name(monitor_id, fallback=""):
    """Nombre bonito del monitor a partir de su ID de EDID."""
    key = ""
    if monitor_id and "\\" in monitor_id:
        parts = monitor_id.split("\\")
        if len(parts) > 1:
            key = parts[1].upper()
    return edid_model_names().get(key) or fallback or monitor_id or "?"


def list_monitors():
    """Devuelve [{device, monitor_id, friendly, hmon, handle, name}]."""
    result = []

    def cb(hmon, _dc, _lp):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            result.append((hmon, info.szDevice))
        return True

    user32.EnumDisplayMonitors(None, None, _MonEnumProc(cb), 0)

    out = []
    for hmon, dev in result:
        entry = {"device": dev, "monitor_id": "", "friendly": "",
                 "hmon": hmon, "handle": None, "name": ""}
        sub = DISPLAY_DEVICEW()
        sub.cb = ctypes.sizeof(sub)
        if user32.EnumDisplayDevicesW(dev, 0, ctypes.byref(sub), 0):
            entry["monitor_id"] = sub.DeviceID.upper()
            entry["friendly"] = sub.DeviceString
        cnt = wintypes.DWORD(0)
        if dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(
                hmon, ctypes.byref(cnt)) and cnt.value:
            arr = (PHYSICAL_MONITOR * cnt.value)()
            if dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, cnt.value, arr):
                entry["handle"] = arr[0].hPhysicalMonitor or None
                entry["name"] = arr[0].szPhysicalMonitor
                # mantenemos abierto un unico handle por monitor
                for i in range(1, cnt.value):
                    dxva2.DestroyPhysicalMonitor(arr[i])
        out.append(entry)
    return out


def close_all(monitors):
    for m in monitors:
        h = m.get("handle")
        if h:
            try:
                dxva2.DestroyPhysicalMonitor(h)
            except Exception:
                pass
            m["handle"] = None


def read_vcp(handle, code):
    if not handle:
        return None
    vt, cur, mx = (wintypes.DWORD(0), wintypes.DWORD(0), wintypes.DWORD(0))
    if not dxva2.GetVCPFeatureAndVCPFeatureReply(
            handle, ctypes.c_ubyte(code), ctypes.byref(vt), ctypes.byref(cur),
            ctypes.byref(mx), None):
        return None
    return int(cur.value), int(mx.value), int(vt.value)


def write_vcp(handle, code, value):
    if not handle:
        return False
    return bool(dxva2.SetVCPFeature(handle, ctypes.c_ubyte(code),
                                     int(value)))


def diagnose(match=""):
    """Informe legible de por qué va (o no) el DDC de cada pantalla."""
    lines = []
    mons = list_monitors()
    if not mons:
        return ["no se ha detectado ninguna pantalla"]
    for m in mons:
        head = "%s [%s]" % (m["friendly"] or m["monitor_id"] or m["device"],
                            m["device"])
        if not m["handle"]:
            lines.append("  %s -> SIN DDC/CI (handle nulo)" % head)
            lines.append("      · revisa en el OSD: DDC/CI = ON")
            lines.append("      · desactiva HDR en Windows para esa pantalla")
            lines.append("      · comprueba que el cable va directo a la GPU")
            continue
        cap = dxva2.GetCapabilitiesStringLength(m["handle"])
        lines.append("  %s -> OK (físico=%r, cap=%d)" %
                     (head, m["name"], cap))
        for code in VCP_CANDIDATES:
            r = read_vcp(m["handle"], code)
            if r and (r[0] or r[1]):
                lines.append("      0x%02X %-16s actual=%-5d máx=%d"
                             % (code, VCP_NAMES.get(code, "?"), r[0], r[1]))
    close_all(mons)
    return lines


class LGMonitor(Integration):
    name = "lg"
    label = "Pantalla LG"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self._mons = []
        self._handle = None
        self._handle_name = ""
        self._handle_id = ""          # monitor_id del objetivo (EDID)
        self.last_error = ""
        self._lock = threading.RLock()
        self.index = int(conf.get("index", 0)) % max(
            1, len(conf.get("modes") or [0, 1, 2]))

    def run(self):
        """Reintenta el enlace DDC cada 10 s.

        En la LG el DDC aparece y desaparece (HDR, reposo de la pantalla…),
        así que se vuelve a enumerar en vez de quedarse con un handle viejo.
        """
        if not self.enabled:
            self.status("desactivada", "off")
            return
        code = int(self.conf.get("code", 0xDC))
        while not self.stopped():
            with self._lock:
                self._open()
                ok = self._handle is not None
                name = self._handle_name
                err = self.last_error
                responds = ok and read_vcp(self._handle, code) is not None
            if ok and responds:
                self.status("listo · " + name, "ok")
            elif ok:
                self.status("0x%02X sin responder: calibrar modos" % code,
                            "warn")
                self.log("LG (%s): el código 0x%02X no responde; ejecuta "
                         "«Calibrar modos…»" % (name, code))
            else:
                self.status(err or "SIN DDC/CI en la pantalla seleccionada",
                            "error")
            self.sleep(10)

    # ---------------------------------------------------------------- utilidades
    def _open(self):
        """Busca SOLO la pantalla configurada.

        Antes, si no la encontraba, caia en la primera con DDC y escribia en
        la BenQ. Con `strict` (por defecto) eso es imposible: si la LG no
        expone DDC no se toca absolutamente nada.
        """
        match = (self.conf.get("match") or "").upper()
        self.close()
        self.last_error = ""
        self._handle_id = ""
        mons = list_monitors()
        self._mons = mons

        if not match:
            with_handle = [m for m in mons if m["handle"]]
            if len(with_handle) == 1:
                self._handle = with_handle[0]["handle"]
                self._handle_name = with_handle[0]["friendly"]
                self._handle_id = with_handle[0]["monitor_id"]
                return with_handle[0]
            self._handle = None
            self.last_error = ("hay %d pantallas con DDC y no hay 'match' "
                               "configurado: no se escribe nada"
                               % len(with_handle))
            return None

        for m in mons:
            hay = (m["monitor_id"] + " " + m["friendly"].upper())
            if match not in hay:
                continue
            if m["handle"]:
                self._handle = m["handle"]
                self._handle_name = display_name(m["monitor_id"],
                                                 m["friendly"])
                self._handle_id = m["monitor_id"]
                return m
            self._handle = None
            self.last_error = ("%s no expone DDC/CI (handle nulo): revisa "
                               "DDC/CI en su OSD y desactiva HDR"
                               % display_name(m["monitor_id"], m["friendly"]))
            return None

        self._handle = None
        self.last_error = ("no se ha encontrado ninguna pantalla con '%s'"
                           % match)
        return None

    def close(self):
        close_all(self._mons)
        self._mons = []
        self._handle = None

    def available(self):
        if self._handle is None:
            self._open()
        return self._handle is not None

    def target_is_lg(self):
        """¿El monitor abierto es la LG (GSM7766)?

        Los códigos que escribe la app (0x15 y los modos 45/46/49) son
        EXCLUSIVOS de la LG. Si `match` apuntara a otra pantalla (p. ej.
        la BenQ), escribirlos corrompería sus ajustes: eso ya pasó una
        vez. Por eso, antes de escribir NADA se comprueba el modelo real
        del monitor abierto, no lo que diga la configuración.
        """
        from .. import config as cfg
        esperado = str(cfg.DEFAULT.get("lg", {}).get("match", "")).upper()
        if not esperado:
            return True                     # sin modelo esperado, no hay red
        return esperado in (self._handle_id or "").upper()

    def current_name(self):
        modes = self.conf.get("modes") or []
        names = self.conf.get("names") or []
        if not modes:
            return "?"
        i = self.index % len(modes)
        return names[i] if i < len(names) else str(modes[i])

    def snapshot(self):
        # El candado es importante: el hilo de estado reabre los handles
        # cada 10 s y, sin esto, una calibración en marcha lee con el
        # handle recién destruido y devuelve pocos o ningún control.
        with self._lock:
            if not self.available():
                return {}
            out = {}
            for code in VCP_CANDIDATES:
                r = read_vcp(self._handle, code)
                if r:
                    out[code] = r
            return out

    def full_snapshot(self, progress=None):
        """Barrido de los 256 códigos VCP (solo lectura, ~16 s)."""
        with self._lock:
            if not self.available():
                return {}
            out = {}
            for code in range(0x00, 0x100):
                if progress is not None and code % 16 == 0:
                    progress(code)
                r = read_vcp(self._handle, code)
                if r and (r[0] or r[1]):
                    out[code] = r
            return out

    def apply(self, value=None):
        """Escribe el modo indicado (o el actual) en la pantalla configurada."""
        with self._lock:
            if not self.available():
                msg = self.last_error or "sin DDC/CI"
                self.status(msg, "error")
                self.log("LG: " + msg)
                return False
            # GUARDIA: solo se escribe en la LG, nunca en otra pantalla
            if not self.target_is_lg():
                msg = ("objetivo '%s' no es la LG: NO se escribe nada "
                       "(los códigos 0x%02X y los modos son de la LG)"
                       % (self._handle_name or "?",
                          int(self.conf.get("code", 0xDC))))
                self.status(msg, "error")
                self.log("LG: " + msg)
                return False
            code = int(self.conf.get("code", 0xDC))
            if read_vcp(self._handle, code) is None:
                msg = ("el código 0x%02X no responde en %s: ejecuta "
                       "«Calibrar modos…»" % (code, self._handle_name))
                self.status(msg, "error")
                self.log("LG: " + msg)
                return False
            if value is None:
                modes = self.conf.get("modes") or []
                if not modes:
                    self.log("no hay modos configurados; ejecuta la "
                             "calibración")
                    return False
                value = modes[self.index % len(modes)]
            ok = write_vcp(self._handle, code, int(value))
            if not ok:
                self.status("SetVCPFeature falló (%s)" % _err(), "error")
                self.log("no se pudo escribir 0x%02X=%s en %s (%s)"
                         % (code, value, self._handle_name, _err()))
                return False
            self.log("escrito 0x%02X=%s en %s"
                     % (code, value, self._handle_name))
            return True

    def cycle(self):
        modes = self.conf.get("modes") or []
        if not modes:
            self.log("no hay modos configurados; ejecuta la calibración")
            return
        if not self.available():
            msg = self.last_error or "sin DDC/CI"
            self.status(msg, "error")
            self.log("LG: " + msg)
            return
        self.index = (self.index + 1) % len(modes)
        self.conf["index"] = self.index
        if self.apply():
            name = self.current_name()
            self.status("modo: %s" % name, "ok")
            self.log("LG -> modo %s (VCP 0x%02X=%s) en %s"
                     % (name, int(self.conf.get("code", 0xDC)),
                        modes[self.index], self._handle_name))
            self.paint(self.app.conf.get("colors", {}).get("lg", "#FF7A00"),
                       "solid")

    def available_monitors(self):
        """Lista [{id, name, has_ddc}] para el selector del panel.

        Se ordena para que la LG (la configurada por defecto) aparezca
        PRIMERA: si no, el selector caía en la primera que enumera
        Windows, que es la BenQ.
        """
        from .. import config as cfg

        mons = list_monitors()
        out = []
        for m in mons:
            mid = m["monitor_id"].split("\\")[1] if "\\" in m["monitor_id"] \
                else m["monitor_id"]
            out.append({"id": mid,
                        "name": display_name(m["monitor_id"], m["friendly"]),
                        "has_ddc": bool(m["handle"])})
        close_all(mons)
        pref = str(cfg.DEFAULT.get("lg", {}).get("match", "")).upper()
        out.sort(key=lambda m: (str(m["id"]).upper() != pref,
                                not m["has_ddc"]))
        return out

    def scan(self):
        """Vuelve a enumerar las pantallas (por si se reconectó)."""
        ok = self._open() is not None and self.available()
        if ok:
            code = int(self.conf.get("code", 0xDC))
            if read_vcp(self._handle, code) is None:
                self.last_error = ("el código 0x%02X no responde en %s: "
                                   "ejecuta «Calibrar modos…»"
                                   % (code, self._handle_name))
                self.log("LG: " + self.last_error)
        return ok
