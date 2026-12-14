"""Enlace serie con el Keybow 2040 (protocolo por líneas ASCII).

El firmware expone dos puertos CDC:
  COM3 = consola REPL (NO tocar)
  COM4 = canal de datos (este módulo)

Si por lo que sea cambian los números, se comprueba hablando: el canal de
datos responde `PONG` a `PING`, mientras que la consola responde con un
NameError de Python.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque

try:
    import serial
    from serial.tools import list_ports
except Exception:                                    # pragma: no cover
    serial = None
    list_ports = None

VID, PID = 0x16D0, 0x08C6


def candidate_ports():
    if list_ports is None:
        return []
    found = []
    for p in list_ports.comports():
        if p.vid == VID and p.pid == PID:
            found.append(p.device)
    # primero el de número más alto: suele ser el canal de datos
    def order(dev):
        m = re.search(r"(\d+)$", dev)
        return -int(m.group(1)) if m else 0
    return sorted(found, key=order)


class KeybowLink(threading.Thread):
    """Hilo lector + cola emisora. Reconecta solo."""

    def __init__(self, on_line, on_status, log=None):
        super().__init__(daemon=True, name="keybow-link")
        self.on_line = on_line
        self.on_status = on_status
        self.log = log or (lambda *_: None)
        self._ser = None
        self._port = None
        self._tx = deque()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._pending = []
        self._pending_lock = threading.Lock()

    # ------------------------------------------------------------------ API
    @property
    def port(self):
        return self._port

    @property
    def connected(self):
        return self._ser is not None and self._ser.is_open

    def send(self, line):
        with self._pending_lock:
            self._pending.append(line)
        self._wake.set()
        # Se deja constancia de lo que se manda a los LED: sin esto solo
        # se veía la respuesta («OK LED») y no si era un color u OFF.
        if line.startswith(("LED ", "BLINK ", "PULSE ")):
            self.log("serial", "→ " + line)

    def set_led(self, n, rgb):
        self.send("LED %d %d %d %d" % (n, rgb[0], rgb[1], rgb[2]))

    def led_off(self, n):
        self.send("LED %d OFF" % n)

    def all_off(self):
        self.send("LED ALL OFF")

    def blink(self, n, rgb, on_ms=160, off_ms=160, times=0):
        self.send("BLINK %d %d %d %d %d %d %d"
                  % (n, rgb[0], rgb[1], rgb[2], on_ms, off_ms, times))

    def pulse(self, n, rgb):
        self.send("PULSE %d %d %d %d" % (n, rgb[0], rgb[1], rgb[2]))

    def brightness(self, value):
        self.send("BRIGHT %d" % int(value))

    def set_action(self, n, action, label=""):
        payload = action if not label else "%s|%s" % (action, label)
        self.send("MAP %d %s" % (n, payload.replace("\n", " ")))

    def reboot(self):
        self.send("REBOOT")

    def stop(self):
        self._stop.set()
        self._wake.set()

    # ------------------------------------------------------------ ciclo vida
    def run(self):
        while not self._stop.is_set():
            if not self.connected:
                if not self._open():
                    self._stop.wait(2.0)
                    continue
            # se alterna escribir/leer: si se vacía la cola entera sin leer
            # se llena el búfer del dispositivo y todo se serializa
            self._pump_tx(limit=4)
            self._read()
        self._close()

    def _open(self):
        ports = candidate_ports()
        if not ports:
            self.on_status(False, "no hay puerto CDC del Keybow")
            return False
        for dev in ports:
            try:
                ser = serial.Serial(dev, 115200, timeout=0.05,
                                    write_timeout=2, exclusive=True)
            except Exception as exc:
                self.log("serial", "%s no abre: %s" % (dev, exc))
                continue
            try:
                ser.reset_input_buffer()
                ser.write(b"PING\n")
                ser.flush()
                deadline = time.time() + 1.2
                buf = b""
                while time.time() < deadline:
                    chunk = ser.read(256)
                    if chunk:
                        buf += chunk
                        if b"PONG" in buf:
                            break
                    else:
                        time.sleep(0.02)
            except Exception as exc:
                self.log("serial", "%s sin respuesta: %s" % (dev, exc))
                buf = b""
            if b"PONG" in buf:
                self._ser = ser
                self._port = dev
                self.on_status(True, dev)
                self.log("serial", "conectado a %s" % dev)
                # entrega lo que se acumuló sin conexión
                with self._pending_lock:
                    pending, self._pending = list(self._pending), []
                self._tx.extend(pending)
                self._wake.set()
                return True
            try:
                ser.close()
            except Exception:
                pass
        self.on_status(False, "ningún puerto respondió a PING")
        return False

    def _close(self):
        with self._lock:
            if self._ser is not None:
                try:
                    self._ser.close()
                except Exception:
                    pass
                self._ser = None
        if self._port:
            self.on_status(False, "desconectado")
            self._port = None

    def _pump_tx(self, limit=6):
        with self._pending_lock:
            if self._pending:
                self._tx.extend(self._pending)
                self._pending.clear()
        sent = 0
        while self._tx and sent < limit:
            with self._lock:
                ser = self._ser
            if ser is None:
                return
            line = self._tx[0]
            try:
                # sin flush(): forzaría a esperar a que el dispositivo lea
                ser.write((line + "\n").encode("ascii", "replace"))
            except Exception as exc:
                self.log("serial", "error escribiendo: %s" % exc)
                with self._lock:
                    self._ser = None
                return
            self._tx.popleft()
            sent += 1
        if not self._tx:
            self._wake.wait(0.25)
            self._wake.clear()

    def _read(self):
        with self._lock:
            ser = self._ser
        if ser is None:
            return
        try:
            waiting = ser.in_waiting
            chunk = ser.read(waiting or 1)
        except Exception as exc:
            self.log("serial", "error leyendo: %s" % exc)
            with self._lock:
                self._ser = None
            return
        if not chunk:
            return
        self._buf = getattr(self, "_buf", b"") + chunk
        while True:
            idx = self._buf.find(b"\n")
            if idx < 0:
                break
            raw = self._buf[:idx]
            self._buf = self._buf[idx + 1:]
            text = raw.decode("utf-8", "replace").strip("\r").strip()
            if text:
                try:
                    self.on_line(text)
                except Exception as exc:
                    self.log("serial", "error de callback: %r" % exc)
