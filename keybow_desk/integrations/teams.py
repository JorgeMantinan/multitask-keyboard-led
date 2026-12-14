"""Teams: detecta los avisos (toasts) que publica la app de Teams en Windows.

Requiere que el usuario dé permiso UNA vez:
  Ajustes -> Privacidad y seguridad -> Notificaciones -> "Permitir que las
  aplicaciones accedan a tus notificaciones" -> activar para python.exe.

No hay administrador ni licencias de nada; todo ocurre en local.
"""
from __future__ import annotations

import asyncio
import threading
import time

from .base import Integration

try:
    from winrt.windows.ui.notifications import NotificationKinds
    from winrt.windows.ui.notifications.management import (
        UserNotificationListener,
        UserNotificationListenerAccessStatus,
    )
    HAS_WINRT = True
    WINRT_ERROR = ""
except Exception as exc:                                 # pragma: no cover
    HAS_WINRT = False
    WINRT_ERROR = str(exc)

ALLOWED = getattr(UserNotificationListenerAccessStatus, "ALLOWED", None) \
    if HAS_WINRT else None


def _is_teams(user_notification):
    """True si el aviso viene de Microsoft Teams."""
    try:
        info = user_notification.app_info
        display = (info.display_info.display_name or "")
    except Exception:
        display = ""
    try:
        aumid = (info.app_user_model_id or "")
    except Exception:
        aumid = ""
    haystack = (display + " " + aumid).lower()
    if not haystack.strip():
        return False
    return ("teams" in haystack) or ("msteams" in haystack) \
        or ("ms-teams" in haystack)


class Teams(Integration):
    name = "teams"
    label = "Teams"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self.loop = None
        self.listener = None
        self.seen = set()
        self.last_hit = 0.0
        self.hold = float(conf.get("hold", 30))

    # ---------------------------------------------------------------- estado
    def acknowledge(self):
        if self.loop and self.listener:
            try:
                asyncio.run_coroutine_threadsafe(self._clear(), self.loop)
            except Exception:
                pass
        self.release()
        self.status("conectado · escuchando avisos", "ok")

    async def _clear(self):
        try:
            await self.listener.clear_notification_history_async()
        except Exception:
            pass

    async def _request(self):
        return await self.listener.request_access_async()

    async def _fetch(self):
        return await self.listener.get_notifications_async(NotificationKinds.TOAST)

    # ------------------------------------------------------------------ hilo
    def _run(self, coro, timeout=15):
        """Corrutina en el bucle del hilo.

        NO se puede usar run_until_complete: ese bucle ya corre en otro
        hilo y lanza «This event loop is already running».
        """
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(
            timeout=timeout)

    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        if not HAS_WINRT:
            self.status("falta el paquete winrt: %s" % WINRT_ERROR[:60], "error")
            return

        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True,
                         name="teams-loop").start()
        time.sleep(0.2)                     # a que el bucle arranque

        try:
            self.listener = UserNotificationListener.current
            status = self._run(self._request())
        except Exception as exc:
            self.status("error de permiso: %s" % exc, "error")
            self.log("UserNotificationListener: %r" % exc)
            return

        if status != ALLOWED:
            self.status("sin permiso: Ajustes > Privacidad > Notificaciones",
                        "error")
            self.log("acceso a notificaciones denegado (%s)" % status)
            while not self.sleep(10):
                try:
                    status = self._run(self._request())
                except Exception:
                    continue
                if status == ALLOWED:
                    break
            if status != ALLOWED:
                return

        self.status("conectado · escuchando avisos", "ok")
        self.log("escuchando toasts de Teams")

        while not self.stopped():
            try:
                items = self._run(self._fetch())
            except Exception as exc:
                self.status("reconectando (%s)" % type(exc).__name__, "warn")
                self.log("lectura de avisos: %r" % exc)
                self.sleep(3)
                continue

            hit = None
            for n in items or []:
                try:
                    ident = (n.id, str(getattr(n, "creation_time", "")))
                except Exception:
                    ident = (str(id(n)),)
                if ident in self.seen:
                    continue
                self.seen.add(ident)
                if _is_teams(n):
                    hit = n
            if len(self.seen) > 400:
                # poda para no crecer sin limite
                self.seen = set(list(self.seen)[-200:])
            if hit is not None:
                self._notify()
            else:
                self.release()          # sin avisos -> apagado
            self.sleep(2.0)

    def _notify(self):
        import time
        self.last_hit = time.time()
        color = self.app.conf.get("colors", {}).get("teams", "#3B82FF")
        # sólido: el parpadeo queda reservado para «ha terminado»
        self.paint(color, "solid")
        self.status("alguien te ha escrito en Teams", "busy")
        self.log("aviso de Teams")
        # se queda encendido hasta que se pulse la tecla o pasen `hold` s
        if self.hold > 0:
            def watcher():
                if self.stopped():
                    return
                if time.time() - self.last_hit >= self.hold:
                    if time.time() - self.last_hit >= self.hold:
                        self.app.post_ui(("release_if_unchanged",
                                          self.name, self.last_hit))
            threading.Timer(self.hold, watcher).start()
