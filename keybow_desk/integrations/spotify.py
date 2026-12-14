"""Spotify: botón naranja que arranca/pausa la música.

1ª opción  : SMTC de Windows (winrt) -> play/pause real *a Spotify*, sin
             foco ni atajos, y sabemos si está sonando.
2ª opción  : tecla de multimedia VK_MEDIA_PLAY_PAUSE (si Spotify nunca se ha
             reproducido no hay sesión SMTC).
3ª opción  : `spotify:` abre la app si ni siquiera está arrancada.
"""
from __future__ import annotations

import asyncio
import ctypes
import os
import threading
import time

from .base import Integration

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as SessionManager,
    )
    HAS_WINRT = True
    WINRT_ERROR = ""
except Exception as exc:                                 # pragma: no cover
    HAS_WINRT = False
    WINRT_ERROR = str(exc)

# MEDIA_PLAYBACK_STATUS
PLAYING = 4
PAUSED = 5
STOPPED = 3

VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_EXTENDED = 0x0001
KEYEVENTF_KEYUP = 0x0002


def _media_key():
    user32 = ctypes.windll.user32
    user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_EXTENDED, 0)
    user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_EXTENDED | KEYEVENTF_KEYUP, 0)


def _spotify_running():
    try:
        out = subprocess_who()
        return "spotify" in out.lower()
    except Exception:
        return False


def subprocess_who():
    import subprocess
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Spotify.exe"],
                       capture_output=True, text=True, timeout=10,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return r.stdout or ""


class Spotify(Integration):
    name = "spotify"
    label = "Spotify"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self.loop = None
        self.session = None
        self.playing = False
        self.manager = None
        # Tras pulsar el botón, el hilo de sondeo NO debe deshacer lo que
        # acaba de hacer el botón mientras Spotify arranca y registra su
        # sesión SMTC (si no, enciende y lo apaga 1 s después).
        # Solo protege hasta que se vea una reproducción REAL: a partir de
        # ahí, si SMTC dice «en pausa» se apaga en el acto.
        self._grace_until = 0.0
        self._seen_playing = False

    # ---------------------------------------------------------------- estado
    def _paint_state(self):
        color = self.app.conf.get("colors", {}).get("spotify", "#26FF74")
        if self.playing:
            self.paint(color, "solid")
            self.status("reproduciendo", "ok")
        else:
            self.release()              # sin música -> apagado
            self.status("en pausa / parado", "ok")

    async def _session_manager(self):
        return await SessionManager.request_async()

    async def _find(self):
        if self.manager is None:
            self.manager = await self._session_manager()
        for s in self.manager.get_sessions():
            try:
                aumid = (s.source_app_user_model_id or "")
            except Exception:
                aumid = ""
            if "spotify" in aumid.lower():
                return s
        try:
            cur = self.manager.get_current_session()
            if cur is not None:
                aumid = (cur.source_app_user_model_id or "")
                if "spotify" in aumid.lower():
                    return cur
        except Exception:
            pass
        return None

    async def _status(self):
        s = await self._find()
        self.session = s
        if s is None:
            return None
        try:
            info = s.get_playback_info()
            return int(info.playback_status)
        except Exception:
            return None

    async def _toggle(self):
        s = await self._find()
        if s is None:
            return False
        try:
            info = s.get_playback_info()
            st = int(info.playback_status)
            if st == PLAYING:
                await s.try_pause_async()
                self.playing = False
            else:
                await s.try_play_async()
                self.playing = True
            return True
        except Exception:
            return False

    # ---------------------------------------------------------------- acciones
    def toggle(self):
        """Lo que hace la tecla del panel / la tecla física."""
        if not self.enabled:
            return
        if self.loop and HAS_WINRT:
            try:
                fut = asyncio.run_coroutine_threadsafe(self._toggle(), self.loop)
                ok = fut.result(timeout=3)
                if ok:
                    self._grace_until = time.monotonic() + 8
                    self._paint_state()
                    return
            except Exception as exc:
                self.log("SMTC no responde: %r" % exc)
        # sin sesión SMTC: arrancar Spotify si hace falta y pulsar play
        try:
            if "spotify" not in subprocess_who().lower():
                os.startfile("spotify:")
                self.log("abriendo Spotify")
                self.sleep(1.5)
        except Exception as exc:
            self.log("no se pudo abrir Spotify: %r" % exc)
        _media_key()
        self.playing = not self.playing
        self._grace_until = time.monotonic() + 8
        if self.playing:
            self._seen_playing = False    # protección hasta ver PLAYING
        self._paint_state()
        self.log("tecla de multimedia enviada (protección de %ds)"
                 % (self._grace_until - time.monotonic()))

    def launch(self):
        try:
            os.startfile("spotify:")
            self.log("abriendo Spotify")
        except Exception as exc:
            self.log("no se pudo abrir Spotify: %r" % exc)

    # ------------------------------------------------------------------ hilo
    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        if not HAS_WINRT:
            self.status("SMTC no disponible (%s)" % WINRT_ERROR[:50], "warn")
            while not self.sleep(3):
                pass
            return
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True,
                         name="spotify-loop").start()
        first = True
        while not self.stopped():
            try:
                # NO run_until_complete: ese bucle ya corre en otro hilo y
                # levanta "This event loop is already running" (por eso
                # salía "no detectado" aunque play/pause funcionaba)
                fut = asyncio.run_coroutine_threadsafe(self._status(),
                                                       self.loop)
                status = fut.result(timeout=5)
            except Exception as exc:
                status = None
                if first:
                    self.log("SMTC: %r" % exc)
            if status is None:
                if self.session is None:
                    if time.monotonic() < self._grace_until:
                        # el botón acaba de encenderlo y Spotify aún no ha
                        # registrado su sesión: NO se deshace
                        self.status("arrancando Spotify…", "busy")
                    else:
                        self.release()
                        self.status("Spotify no detectado (arráncalo una vez)",
                                    "warn")
            else:
                # Hay sesión SMTC: se confía en ella. Verde mientras
                # reproduce, APAGADO en cuanto pausa.
                nuevo = (status == PLAYING)
                if (not nuevo and not self._seen_playing
                        and time.monotonic() < self._grace_until):
                    nuevo = self.playing   # Spotify aún arrancando
                if nuevo:
                    self._seen_playing = True
                if first or nuevo != self.playing:
                    self.playing = nuevo
                    self._paint_state()
                if first:
                    self.log("sesión SMTC de Spotify localizada")
            first = False
            self.sleep(1.2)
