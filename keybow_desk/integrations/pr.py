"""PRs de GitHub pendientes de revisión (usa el CLI `gh`, ya instalado).

`gh pr list --review-requested @me` devuelve los PRs que tienes que revisar.
No hace falta token: reutiliza la sesión de `gh auth login`.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from .base import Integration

MODES = {
    "review-requested": ("los que tienes que revisar",
                         ["--review-requested", "@me"]),
    "authored": ("los que has abierto tú",
                 ["--author", "@me"]),
}

SEARCH_URL = {
    "review-requested": "https://github.com/pulls?q=is%3Apr+is%3Aopen"
                        "+review-requested%3A%40me",
    "authored": "https://github.com/pulls?q=is%3Apr+is%3Aopen+author%3A%40me",
}


class PRReview(Integration):
    name = "pr"
    label = "PR de GitHub"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self.count = 0
        self.items = []
        self.shown = 0
        self.acked = False

    # ---------------------------------------------------------------- estado
    def acknowledge(self):
        self.acked = True
        self._paint_state()

    def _paint_state(self):
        color = self.app.conf.get("colors", {}).get("pr", "#FF3DC8")
        if self.count and not self.acked:
            # sólido: el parpadeo queda reservado para «ha terminado»
            self.paint(color, "solid")
            self.status("%d PR esperando revisión" % self.count, "busy")
        elif self.count:
            self.paint(color, "solid")
            self.status("%d PR (revisados/ignorados)" % self.count, "warn")
        else:
            self.release()              # sin PR -> apagado
            self.status("sin PR pendientes", "ok")

    def _gh(self, args, timeout=60):
        # `gh pr list` exige estar dentro de un repo; `gh search prs`
        # busca en todos a la vez y no necesita directorio de trabajo.
        cmd = ["gh", "search", "prs", "--state", "open", "--limit", "50",
               "--json", "number,title,url,repository"] + list(args)
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def fetch(self):
        mode = self.conf.get("mode", "review-requested")
        label, args = MODES.get(mode, MODES["review-requested"])
        r = self._gh(args)
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip().splitlines()
            raise RuntimeError(err[0] if err else "gh devolvió %s"
                               % r.returncode)
        return json.loads(r.stdout or "[]")

    # ------------------------------------------------------------------ hilo
    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        if shutil.which("gh") is None:
            self.status("falta el CLI de GitHub (gh)", "error")
            self.log("instala gh: winget install GitHub.cli")
            return
        self.status("comprobando…", "off")
        first = True
        backoff = 30
        while not self.stopped():
            try:
                items = self.fetch()
            except Exception as exc:
                self.status("error: %s" % str(exc)[:60], "error")
                self.log("gh: %r" % exc)
                self.sleep(backoff)
                backoff = min(backoff * 2, 600)
                continue
            backoff = 30
            new = len(items)
            if new != self.count:
                if new > self.count:
                    self.acked = False
                    self.log("PR: %d pendientes (antes %d)" % (new, self.count))
                self.count = new
                self.items = items
                self._paint_state()
            elif first:
                self._paint_state()
            first = False
            self.sleep(float(self.conf.get("poll", 90)))

    def open_in_browser(self):
        import webbrowser
        url = SEARCH_URL.get(self.conf.get("mode", "review-requested"),
                             SEARCH_URL["review-requested"])
        webbrowser.open(url)
        self.log("abriendo " + url)
