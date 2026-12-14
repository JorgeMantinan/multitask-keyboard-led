"""Gmail: aviso amarillo cuando entra un correo nuevo.

Usa IMAP con la librería estándar (Python 3.14). La contraseña de aplicación
se guarda en %APPDATA%\\keybow-desk\\secrets.json y nunca sale de este equipo.
"""
from __future__ import annotations

import imaplib

from .base import Integration


class Gmail(Integration):
    name = "gmail"
    label = "Gmail"

    def __init__(self, app, conf, password_getter):
        super().__init__(app, conf)
        self._get_password = password_getter
        self.last_uid = 0
        self.state = "idle"
        self.unread = 0

    # ----------------------------------------------------------------- estado
    def acknowledge(self):
        """El usuario pulsa la tecla de Gmail: se apaga el aviso."""
        if self.state != "idle":
            self.state = "idle"
            self.release()

    def _max_uid(self, imap):
        typ, data = imap.uid("search", None, "ALL")
        if typ != "OK" or not data or not data[0]:
            return 0
        uids = data[0].split()
        return int(uids[-1]) if uids else 0

    def _unread(self, imap):
        typ, data = imap.uid("search", None, "UNSEEN")
        if typ != "OK" or not data or not data[0]:
            return 0
        return len(data[0].split())

    # ------------------------------------------------------------------ hilo
    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        user = (self.conf.get("user") or "").strip()
        raw = self._get_password() or ""
        # Google la muestra en bloques de 4: se ignoran espacios y guiones
        password = "".join(ch for ch in raw if ch.isalnum())
        if not user:
            self.status("falta la cuenta de correo", "error")
            self.log("escribe la cuenta en el panel y pulsa "
                     "«Contraseña de aplicación…»")
            return
        if not password:
            self.status("falta la contraseña de aplicación", "error")
            self.log("pulsa «Contraseña de aplicación…» para guardarla")
            return

        first = True
        backoff = 10
        while not self.stopped():
            imap = None
            try:
                imap = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
                imap.login(user, password)
                imap.select("INBOX")
                self.unread = self._unread(imap)
                if first:
                    self.last_uid = self._max_uid(imap)
                    first = False
                    self.status("conectado (%s) · %d sin leer"
                                % (user, self.unread), "ok")
                    self.release()
                backoff = 15

                # el bucle de espera: refresca el contador cada poll segundos
                while not self.stopped():
                    if self.sleep(float(self.conf.get("poll", 60))):
                        break
                    typ, _ = imap.noop()
                    if typ != "OK":
                        raise imaplib.IMAP4.abort("NOOP")
                    current = self._max_uid(imap)
                    if current > self.last_uid:
                        delta = current - self.last_uid
                        self.last_uid = current
                        self.unread = self._unread(imap)
                        self.state = "new"
                        color = self.app.conf.get("colors", {}).get(
                            "gmail", "#FFFF00")
                        # sólido: el parpadeo queda reservado para
                        # «ha terminado de ejecutarse»
                        self.paint(color, "solid")
                        self.status("correo nuevo · %d sin leer" % self.unread,
                                    "busy")
                        self.log("nuevo correo (+%d en la bandeja)" % delta)
                    else:
                        self.unread = self._unread(imap)
                        if self.state != "new":
                            self.release()
                            self.status("barrido · %d sin leer" % self.unread,
                                        "ok")
            except (imaplib.IMAP4.abort, OSError, TimeoutError) as exc:
                self.status("reconectando (%s)" % type(exc).__name__, "warn")
                self.log("IMAP caído: %r" % exc)
                self.sleep(backoff)
                backoff = min(backoff * 2, 300)
            except imaplib.IMAP4.error as exc:
                # credenciales incorrectas: no tiene sentido reintentar
                # cada pocos segundos
                self.status("acceso rechazado: %s" % str(exc)[:60], "error")
                self.log("IMAP: %r (cuenta o contraseña incorrectas)" % exc)
                self.sleep(600)
            except Exception as exc:
                self.status("error: %s" % exc, "error")
                self.log("IMAP error: %r" % exc)
                self.sleep(max(backoff, 30))
            finally:
                if imap is not None:
                    try:
                        imap.logout()
                    except Exception:
                        pass
