"""Persistencia de la configuración de Keybow Desk.

Todo lo que el panel cambia se guarda aquí. `keymap.json` además se copia a
la unidad CIRCUITPY (D:\\) para que el Keybow arranque con el mismo mapa
aunque la app no esté en marcha.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

APP = "keybow-desk"
DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP
CONFIG_PATH = DATA_DIR / "config.json"
SECRETS_PATH = DATA_DIR / "secrets.json"

# iconos del proyecto (viven en la raíz del repo, junto a README)
ROOT_DIR = Path(__file__).resolve().parent.parent
ICON_PATH = ROOT_DIR / "favicon.ico"      # barra de tareas / Alt+Tab
LOGO_PATH = ROOT_DIR / "logo.png"         # cabecera del README

KEY_COUNT = 16

# Orden visual. La primera fila es la mas cercana al cable USB, tal y como
# aparece en los comentarios del codigo original del teclado.
ROWS_TOP_DOWN = [
    [3, 7, 11, 15],
    [2, 6, 10, 14],
    [1, 5, 9, 13],
    [0, 4, 8, 12],
]

# ------------------------------------------------------------------ colores
# Blanco usa los tres LEDs a tope = la maxima luminosidad posible. Amarillo
# (R+G) es el segundo. Todo va a brillo maximo porque las teclas tapan los
# LED: no se atenúa nada.
PROJECT_COLOR = "#FFFFFF"     # los 8 proyectos, el color mas vistoso
GMAIL_COLOR = "#FFFF00"
TEAMS_COLOR = "#3B82FF"
SPOTIFY_COLOR = "#00FF00"     # verde puro: cero azul, el que ya ha
                              # probado el botón «Probar LED» y funciona
LG_COLOR = "#FF7A00"           # naranja
PR_COLOR = "#FF3DC8"          # magenta: PR pendiente de revision
VSC_COLOR = "#B14BFF"         # violeta: abrir todo en VS Code
VSCMOVE_COLOR = "#00FFFF"     # cian: mover ventanas a la otra pantalla
OFF_COLOR = "#FF3B30"         # rojo: tecla de arriba-derecha, apaga todo

OWNERS = {
    None: "",
    "project1": "Proyecto 1",
    "project2": "Proyecto 2",
    "project3": "Proyecto 3",
    "project4": "Proyecto 4",
    "project5": "Proyecto 5",
    "project6": "Proyecto 6",
    "project7": "Proyecto 7",
    "project8": "Proyecto 8",
    "gmail": "Gmail",
    "teams": "Teams",
    "spotify": "Spotify",
    "lg": "Pantalla LG",
    "pr": "PR pendiente",
    "vsc": "Abrir en VS Code",
    "vscmove": "Mover ventanas",
    "off": "Apagar todo",
}

ACTIONS = {
    "none": "Ninguna (solo LED)",
    "panel": "Panel (avisa al PC)",
    "key": "Tecla simple",
    "combo": "Combinación",
    "media": "Multimedia",
}

# Teclas de ACCIÓN (no indicadores): siempre encendidas para localizarlas
ACTION_OWNERS = {"lg", "vsc", "vscmove", "off"}

# Disposición v2: LOS 8 PROYECTOS EN LAS DOS FILAS DE ABAJO, con P1-P4 en
# la última fila (los 4 últimos botones del teclado).
#
#   fila 1 (cable USB)   3   7  11  15   mover · VS Code · LG · apagar
#   fila 2               2   6  10  14   Gmail · Teams · Spotify · PR
#   fila 3               1   5   9  13   P5 · P6 · P7 · P8
#   fila 4 (abajo)       0   4   8  12   P1 · P2 · P3 · P4
LAYOUT = {
    3: "vscmove", 7: "vsc", 11: "lg", 15: "off",
    2: "gmail", 6: "teams", 10: "spotify", 14: "pr",
    1: "project5", 5: "project6", 9: "project7", 13: "project8",
    0: "project1", 4: "project2", 8: "project3", 12: "project4",
}


def _key(action="none", label="", color="#000000", owner=None):
    return {"action": action, "label": label, "color": color, "owner": owner}


def default_keys():
    keys = {str(i): _key() for i in range(KEY_COUNT)}
    for n, owner in LAYOUT.items():
        keys[str(n)] = _key("panel", owner, OWNER_COLOR[owner], owner)
    return keys


OWNER_COLOR = {
    "project1": PROJECT_COLOR, "project2": PROJECT_COLOR,
    "project3": PROJECT_COLOR, "project4": PROJECT_COLOR,
    "project5": PROJECT_COLOR, "project6": PROJECT_COLOR,
    "project7": PROJECT_COLOR, "project8": PROJECT_COLOR,
    "gmail": GMAIL_COLOR, "teams": TEAMS_COLOR, "spotify": SPOTIFY_COLOR,
    "lg": LG_COLOR, "pr": PR_COLOR, "vsc": VSC_COLOR,
    "vscmove": VSCMOVE_COLOR, "off": OFF_COLOR,
}


def default_colors():
    # Los 8 proyectos comparten SIEMPRE un único color (`project`): no se
    # permite que cada slot tenga el suyo.
    out = {"project": PROJECT_COLOR}
    for k in ("project1", "project2", "project3", "project4",
              "project5", "project6", "project7", "project8"):
        out[k] = PROJECT_COLOR
    out.update({"gmail": GMAIL_COLOR, "teams": TEAMS_COLOR,
                "spotify": SPOTIFY_COLOR, "lg": LG_COLOR,
                "pr": PR_COLOR, "vsc": VSC_COLOR,
                "vscmove": VSCMOVE_COLOR, "off": OFF_COLOR})
    return out


DEFAULT = {
    "brightness": 100,
    "rotated": False,
    "layout_version": 2,
    "keys": default_keys(),
    "colors": default_colors(),
    "states": {
        # REGLA: ejecutándose = APAGADO · terminado (o detenido esperándote)
        # = PARPADEO · sin nada que avisar = APAGADO
        "running": "off",
        "done_color": "",            # vacío = color asignado al slot
        "done_mode": "blink",
        "attention_mode": "blink",
        "blink_ms": 510,             # medio ciclo: 3× más lento (era 170)
        "fail_color": "#FF0000",
        "attention_color": "#FFFFFF",
    },
    "opencode": {
        "enabled": True,
        "url": "",
        "slots": [""] * 8,               # projectID por slot, "" = automatico
        "finished_blink_ms": 150,
        "finished_blink_times": 6,
        "hold_finished": True,
        # carpetas que NUNCA deben ocupar un botón en «(automático)»:
        # raíces de sistema y la carpeta de usuario (se expanden %VAR%)
        "ignore": ["%USERPROFILE%", "%SystemDrive%\\", "%WINDIR%",
                   "%WINDIR%\\system32"],
    },
    "gmail": {"enabled": False, "user": "", "poll": 60},
    "teams": {"enabled": True, "hold": 30},
    "spotify": {"enabled": True},
    "pr": {"enabled": True, "poll": 90, "mode": "review-requested"},
    "vsc": {"enabled": True, "auto_opencode": True, "max_windows": 8,
            "command": "opencode --continue", "folders": []},
    "lg": {
        "enabled": True,
        "match": "GSM7766",
        "strict": True,                   # NUNCA escribir en otra pantalla
        # Calibrado en esta LG ULTRAGEAR (GSM7766): el modo de juego está
        # en el VCP 0x15, no en 0xDC como en la BenQ.
        "code": 21,                       # 0x15
        "modes": [45, 46, 49],            # Gamer 1 / Gamer 2 / Vivid
        "names": ["Gamer 1", "Gamer 2", "Vivid"],
        "index": 0,
    },
    "log": [],
    "log_height": 150,                  # altura del registro (arrastrable)
}


def load(path=CONFIG_PATH):
    cfg = copy.deepcopy(DEFAULT)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return cfg
    if not isinstance(data, dict):
        return cfg
    # Versión del FICHERO (no del DEFAULT): así la migración se dispara
    # aunque el DEFAULT ya traiga la versión nueva.
    file_version = int(data.get("layout_version", 1) or 1)
    for section in ("colors", "opencode", "gmail", "teams",
                    "spotify", "pr", "vsc", "lg"):
        if isinstance(data.get(section), dict):
            cfg[section].update(data[section])
    # NOTA: `states` NO se lee del fichero. Es comportamiento del código
    # (apagado = ejecutando, parpadeo = terminado…), no un ajuste de
    # usuario: si se leyera, una instancia vieja que guardara "pulse"
    # volvería a reactivar el parpadeo mientras se ejecuta.
    for scalar in ("brightness", "rotated", "log_height"):
        if scalar in data:
            cfg[scalar] = data[scalar]
    if isinstance(data.get("keys"), dict):
        for k, v in data["keys"].items():
            if str(k).isdigit() and isinstance(v, dict):
                base = cfg["keys"].get(str(int(k)))
                if base is None:
                    base = _key()
                merged = dict(base)
                merged.update(v)
                cfg["keys"][str(int(k))] = merged
    # migracion: si el config viejo tenia 4 slots, rellenar los 8
    slots = cfg["opencode"].get("slots")
    if not isinstance(slots, list) or len(slots) != 8:
        cfg["opencode"]["slots"] = (list(slots or []) + [""] * 8)[:8] \
            if isinstance(slots, list) else [""] * 8
    # migracion: un único color para los 8 proyectos
    project = cfg["colors"].get("project") or PROJECT_COLOR
    cfg["colors"]["project"] = project
    for i in range(1, 9):
        cfg["colors"]["project%d" % i] = project

    # migracion de disposicion: v1 = proyectos en las filas de arriba,
    # v2 = proyectos en las DOS FILAS DE ABAJO (P1..P4 en la ultima).
    if file_version < 2:
        fresh = default_keys()
        for i in range(KEY_COUNT):
            old = cfg["keys"].get(str(i), {})
            action = str(old.get("action", "none"))
            if action.startswith(("key:", "combo:", "media:")):
                continue          # macro escrita a mano: se respeta
            cfg["keys"][str(i)] = fresh[str(i)]
        cfg["layout_version"] = 2
    return cfg


def save(cfg, path=CONFIG_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    data = {k: v for k, v in cfg.items() if k != "states"}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def save_fields(mapping, path=CONFIG_PATH):
    """Guarda SOLO unos campos concretos sobre lo que ya hay en el fichero.

    Se usa al cerrar la app: si se guardara el config completo, una
    instancia que arrancó con los valores viejos revierte en el fichero
    cualquier cambio hecho fuera (le pasó al color de Spotify, que volvió
    de #FF0000 a #26FF74 al cerrar).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    data.update(mapping)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_secrets():
    try:
        with open(SECRETS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_secrets(data):
    SECRETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(SECRETS_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    try:
        os.chmod(SECRETS_PATH, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------- utilidades
def hex_to_rgb(value):
    v = (value or "#000000").lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    try:
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def dim(rgb, factor=0.25):
    return tuple(int(c * factor) for c in rgb)


def find_circuitpy_drive():
    """Localiza la unidad CIRCUITPY mirando las etiquetas de volumen."""
    import ctypes
    import string
    for letter in reversed(string.ascii_uppercase):
        root = Path(letter + ":\\")
        try:
            if not root.exists():
                continue
            buf = ctypes.create_unicode_buffer(261)
            if ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(str(root)), buf, 261, None, None, None,
                    None, 0) and buf.value.upper() == "CIRCUITPY":
                return str(root)
        except Exception:
            continue
    for letter in reversed(string.ascii_uppercase):
        root = Path(letter + ":\\")
        try:
            if (root / "boot_out.txt").exists() and (root / "code.py").exists():
                return str(root)
        except Exception:
            continue
    return None
