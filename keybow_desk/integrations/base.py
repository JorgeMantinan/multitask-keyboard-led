"""Base común de las integraciones.

No hereda de `threading.Thread` a propósito: así cada integración se puede
rearrancar cuantas veces haga falta (activar/desactivar desde el panel).
"""
from __future__ import annotations

import threading


class Integration:
    name = "base"
    label = "Base"

    def __init__(self, app, conf):
        self.app = app
        self.conf = conf or {}
        self._stop = threading.Event()
        self._thread = None
        self._enabled = bool(self.conf.get("enabled", True))
        self._off_state = False

    # ------------------------------------------------------------ ciclo vida
    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._target,
                                         daemon=True,
                                         name="int-" + self.name)
        self._thread.start()

    def _target(self):
        try:
            self.run()
        except Exception as exc:                    # pragma: no cover
            self.status("error inesperado: %s" % exc, "error")
            self.log("excepción en %s: %r" % (self.name, exc))

    def run(self):                                 # pragma: no cover
        pass

    def shutdown(self):
        self._stop.set()

    def is_alive(self):
        return bool(self._thread and self._thread.is_alive())

    def sleep(self, seconds):
        try:
            return self._stop.wait(float(seconds))
        except Exception:
            return True

    def stopped(self):
        return self._stop.is_set()

    # ---------------------------------------------------------------- estado
    @property
    def enabled(self):
        return self._enabled

    def set_enabled(self, value):
        self._enabled = bool(value)
        self.conf["enabled"] = self._enabled

    def status(self, text, level="off"):
        """level: off | ok | warn | error | busy"""
        self.app.post_ui(("status", self.name, text, level))

    def log(self, msg):
        self.app.post_ui(("log", self.name, msg))

    def paint(self, color, mode="solid", times=0, dimmed=False):
        self._off_state = False
        self.app.post_ui(("paint", self.name, color, mode, times, dimmed))

    def paint_off(self):
        """Apaga la tecla: es el estado de reposo de los indicadores.

        Se guardó el estado para no reenviar «apagar» cada 2 segundos
        desde los bucles que refrescan.
        """
        if self._off_state:
            return
        self._off_state = True
        self.app.post_ui(("paint_off", self.name))

    def release(self):
        """Sin nada que avisar -> apagado."""
        self.paint_off()
