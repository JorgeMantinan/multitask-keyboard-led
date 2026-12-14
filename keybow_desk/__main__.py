"""Punto de entrada de Keybow Desk:  python -m keybow_desk [--replace]"""
from __future__ import annotations

import os
import subprocess
import sys
import time


def _kill_previous(dry=False):
    """Cierra las instancias anteriores para liberar COM4.

    Se hace desde Python (argv, sin shell) para no liarse con las comillas
    de cmd.exe. `--replace` lo invoca run.bat.

    Se buscan python.exe Y pythonw.exe: la app puede haber arrancado sin
    consola (pythonw) y si solo se mirara python.exe no se detectaría.
    """
    me = os.getpid()
    action = ("Write-Output $_.CommandLine" if dry else
              "Stop-Process -Id $_.ProcessId -Force")
    cmd = ("Get-CimInstance Win32_Process | Where-Object { "
           "$_.ProcessId -ne %d -and "
           "(($_.Name -eq 'python.exe') -or ($_.Name -eq 'pythonw.exe')) "
           "-and $_.CommandLine -like '*keybow_desk*' } | "
           "ForEach-Object { %s }") % (me, action)
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, text=True, timeout=20,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        if dry:
            return (out.stdout or "").strip()
    except Exception:
        return ""
    time.sleep(1.5)          # a que Windows suelte COM4
    return ""


def _install_excepthook():
    """Vuelca cualquier excepción a un fichero.

    Sin esto, arrancando con pythonw (sin consola) un error de import o de
    arranque sería invisible: la ventana simplemente no llegaría a salir.
    """
    import traceback
    from pathlib import Path

    def hook(t, v, tb):
        txt = "".join(traceback.format_exception(t, v, tb))
        try:
            p = Path(os.environ.get("APPDATA", ".")) / "keybow-desk"
            p.mkdir(parents=True, exist_ok=True)
            with open(p / "arranque.log", "a", encoding="utf-8") as fh:
                fh.write("%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                      txt))
        except Exception:
            pass
        try:
            sys.stderr.write(txt)
        except Exception:
            pass

    sys.excepthook = hook


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--if-not-running" in argv:
        # lo usa la tarea programada al conectar el teclado: si ya hay una
        # instancia viva no se arranca otra (pelearían por COM4)
        if _kill_previous(dry=True):
            return 0
    elif "--replace" in argv:
        _kill_previous()
    elif "--dry-run" in argv:
        found = _kill_previous(dry=True)
        print("instancias que se cerrarían:")
        print(found or "  (ninguna)")
        return 0

    from .panel import KeybowDesk
    app = KeybowDesk()
    app.run()
    return 0


if __name__ == "__main__":
    _install_excepthook()
    sys.exit(main())
