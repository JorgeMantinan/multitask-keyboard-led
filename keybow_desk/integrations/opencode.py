"""Integración con OpenCode: un LED por proyecto.

Fuente de verdad: la API HTTP del servidor de OpenCode
  GET /api/info                 -> url base
  GET /api/project              -> proyectos
  GET /api/session/active       -> sesiones en marcha
  GET /api/session/{id}         -> a qué proyecto pertenece
  GET /api/event  (SSE)         -> session.execution.*, permission.asked,
                                    form.created (opciones), ...

La API está **autenticada**. El par usuario/contraseña vive en
`%USERPROFILE%\\.local\\state\\opencode\\service.json` (campo `password`,
usuario `opencode`, HTTP Basic). Si el servicio se reinicia cambia la
contraseña, así que ante un 401 se vuelve a leer ese fichero.

El hilo usa SSE cuando puede y si se cae pasa a consultar cada 1,5 s, así el
LED nunca se queda congelado.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time

import requests

from .base import Integration

EXEC_STARTED = "session.execution.started"
EXEC_OK = "session.execution.succeeded"
EXEC_FAIL = "session.execution.failed"
EXEC_INT = "session.execution.interrupted"
IDLE = "session.idle"
PERMISSION = "permission.asked"
PERMISSION_REPLIED = "permission.replied"
# «opciones para seguir»: OpenCode abre un formulario con varias choices
FORM_CREATED = "form.created"
FORM_REPLIED = "form.replied"
FORM_CANCELLED = "form.cancelled"
WAIT_EVENTS = (PERMISSION, FORM_CREATED, PERMISSION_REPLIED,
               FORM_REPLIED, FORM_CANCELLED)

SLOTS = 8          # ocho teclas de proyecto


def _base(path):
    """Último componente de una ruta, con / o con \\."""
    p = (path or "").replace("/", "\\").rstrip("\\")
    return p.split("\\")[-1] if p else ""

SERVICE_JSON = os.path.expandvars(
    r"%USERPROFILE%\.local\state\opencode\service.json")
BASIC_USER = "opencode"


class OpenCode(Integration):
    name = "opencode"
    label = "OpenCode"

    def __init__(self, app, conf):
        super().__init__(app, conf)
        self.base = (conf.get("url") or "").rstrip("/")
        self.password = ""
        self.auth = None
        self.projects = []
        self.session_project = {}     # sessionID -> projectID
        self.active = set()           # sesiones vivas
        self.busy = set()             # sesiones con EJECUCIÓN en marcha
        self.attention = set()        # esperando permiso o formulario
        self._attn_ev = set()         # lo que han dicho los eventos SSE
        self._attn_api_perm = set()   # la API: permisos pendientes
        self._attn_api_form = set()   # la API: formularios pendientes
        self._huerfanas = set()       # sesiones aún sin carpeta (aviso)
        self._descartadas = {}        # carpetas de sistema descartadas
        self._ignored_cache = None    # lista «ignore» ya expandida
        self._fake = set()            # projectIDs ficticios (solo VS Code)
        self._pid_dir = {}            # projectID -> carpeta (red de nombre)
        self.slot_state = ["idle"] * SLOTS
        self.slot_done = [False] * SLOTS
        self.slot_project = [None] * SLOTS
        self._painted = [""] * SLOTS
        self._last_ev_refresh = 0.0
        self._auto_map = {}          # slot -> projectID (asignación estable)
        self._dir_project = {}
        self._by_project = {}

    # ------------------------------------------------------------ autenticación
    @staticmethod
    def _read_service():
        try:
            with open(SERVICE_JSON, encoding="utf-8") as fh:
                data = json.load(fh)
            url = (data.get("url") or "").rstrip("/")
            pwd = data.get("password") or ""
            if url and pwd:
                return url, pwd
        except Exception:
            pass
        return None

    def _load_service(self):
        info = self._read_service()
        if info:
            self.base, self.password = info
            self.auth = requests.auth.HTTPBasicAuth(BASIC_USER, self.password)
            return True
        return False

    def _get(self, path, timeout=5, stream=False, headers=None, first=True):
        if not self.base:
            return None
        if self.auth is None:
            self._load_service()
        try:
            r = requests.get(self.base + path, timeout=timeout,
                             stream=stream, headers=headers or {},
                             auth=self.auth)
        except Exception as exc:
            self.log("GET %s: %r" % (path, exc))
            return None
        if r.status_code == 401 and first and self._load_service():
            # el servicio se reinició y cambió la contraseña
            try:
                r = requests.get(self.base + path, timeout=timeout,
                                 stream=stream, headers=headers or {},
                                 auth=self.auth)
            except Exception as exc:
                self.log("GET %s (reintento): %r" % (path, exc))
                return None
        return r

    def _sse_headers(self):
        return {"Accept": "text/event-stream"}

    # ----------------------------------------------------------------- API
    @staticmethod
    def _cli_info():
        try:
            out = subprocess.run(
                ["cmd.exe", "/c", "opencode", "api", "get", "/api/info"],
                capture_output=True, text=True, timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW)
            data = json.loads(out.stdout or "{}")
            urls = data.get("urls") or []
            return urls[0].rstrip("/") if urls else None
        except Exception as exc:
            return None

    @staticmethod
    def _url_from_log():
        candidates = [
            os.path.expandvars(r"%USERPROFILE%\.local\share\opencode"
                               r"\log\opencode.log"),
            os.path.expandvars(r"%LOCALAPPDATA%\opencode\log\opencode.log"),
        ]
        for path in candidates:
            try:
                size = os.path.getsize(path)
                with open(path, "rb") as fh:
                    fh.seek(max(0, size - 1_000_000))
                    tail = fh.read().decode("utf-8", "replace")
            except Exception:
                continue
            found = re.findall(r"http://127\.0\.0\.1:(\d+)", tail)
            if found:
                return "http://127.0.0.1:%s" % found[-1]
        return None

    def discover(self):
        configured = (self.conf.get("url") or "").rstrip("/")
        info = self._read_service()
        pwd = info[1] if info else ""

        candidates = []
        if configured:
            candidates.append(configured)
        if info and info[0]:
            candidates.append(info[0])
        cli = self._cli_info()
        if cli and cli not in candidates:
            candidates.append(cli)
        logged = self._url_from_log()
        if logged and logged not in candidates:
            candidates.append(logged)

        for url in candidates:
            self.base = url
            self.password = pwd
            self.auth = (requests.auth.HTTPBasicAuth(BASIC_USER, pwd)
                         if pwd else None)
            if self.fetch_projects(quiet=True):
                return self.base
        self.base = ""
        return None

    def fetch_projects(self, quiet=False):
        r = self._get("/api/project", timeout=6)
        if r is not None and r.ok:
            try:
                self.projects = r.json()
            except Exception:
                self.projects = []
            # red de nombre: si más adelante el proyecto desaparece un
            # momento de la lista, su carpeta sigue disponible para el
            # rótulo del botón
            for p in self.projects:
                if p.get("id") and p.get("canonical"):
                    self._pid_dir[p["id"]] = p["canonical"]
            return self.projects
        if not quiet:
            self.log("no se pudieron leer los proyectos (%s)"
                     % (r.status_code if r is not None else "sin respuesta"))
        return []

    def _project_from_dir(self, directory):
        """Carpeta -> projectID usando /api/project (sin llamadas por sesión)."""
        if not directory:
            return None
        d = directory.rstrip("\\/").lower()
        if d in self._dir_project:
            return self._dir_project[d]
        pid = None
        for p in self.projects:
            if (p.get("canonical") or "").rstrip("\\/").lower() == d:
                pid = p["id"]
                break
        if pid:
            # SOLO se cachean los aciertos: un None temporal (proyecto
            # que aún no se ha creado o lista incompleta) dejaba la
            # sesión «sin carpeta» para siempre
            self._dir_project[d] = pid
        return pid

    def _resolve_session(self, sid):
        if sid in self.session_project or not self.base:
            return self.session_project.get(sid)
        r = self._get("/api/session/%s" % sid, timeout=4)
        if r is not None and r.ok:
            try:
                data = r.json()
            except Exception:
                return None
            if isinstance(data, dict) and isinstance(data.get("data"), dict):
                data = data["data"]
            if not isinstance(data, dict):
                return None
            pid = data.get("projectID") or data.get("project_id")
            location = data.get("location") or {}
            directory = (location.get("directory")
                         or data.get("directory") or data.get("cwd") or "")
            if not pid:
                for p in self.projects:
                    if (p.get("canonical") or "").lower() == directory.lower():
                        pid = p["id"]
                        break
            if not pid and directory:
                pid = self._project_from_dir(directory)
            if not pid:
                # NO se cachea el None: se reintenta en el próximo
                # refresco (el proyecto puede estar creándose)
                return None
            self.session_project[sid] = pid
            if directory:
                self._pid_dir[pid] = directory
            return pid
        return None

    def fetch_active(self):
        r = self._get("/api/session/active", timeout=4)
        if r is None or not r.ok:
            return self.active
        try:
            payload = r.json()
        except Exception:
            return self.active
        data = payload.get("data", payload) if isinstance(payload, dict) \
            else payload
        active = set(data.keys()) if isinstance(data, dict) else set()
        self.active = active
        for sid in list(active):
            self._resolve_session(sid)
        return active

    # --------------------------------------------------------------- estados
    def _sort_key(self, pid):
        for p in self.projects:
            if p.get("id") == pid:
                return (p.get("canonical") or "").lower()
        return str(pid)

    def _ignored_paths(self):
        """Carpetas que NUNCA deben ocupar un botón (raíces de sistema,
        carpeta de usuario…). Se expanden %VAR% y se normalizan."""
        if getattr(self, "_ignored_cache", None) is not None:
            return self._ignored_cache
        out = set()
        for raw in (self.conf.get("ignore") or []):
            try:
                p = os.path.expandvars(raw)
            except Exception:
                p = raw
            p = os.path.expanduser(p)
            out.add(os.path.normpath(p).lower().rstrip("\\/")
                    if p else "")
        self._ignored_cache = out
        return out

    def _is_ignored(self, pid):
        """¿Este proyecto es una carpeta de sistema que no interesa?"""
        if not pid:
            return False
        ign = self._ignored_paths()
        if not ign:
            return False
        for p in self.projects:
            if p.get("id") == pid:
                path = p.get("canonical") or ""
                break
        else:
            path = self._pid_dir.get(pid) or ""
        if not path:
            return False
        return os.path.normpath(path).lower().rstrip("\\/") in ign

    def _open_pids(self, by_project=None):
        """ProjectIDs de los proyectos con una ventana de VS Code abierta.

        `/api/session/active` devuelve `{"type":"running"}`: SOLO las
        sesiones que están ejecutando. Los proyectos abiertos en reposo
        no aparecían en ningún botón (de 9 abiertos solo se veían 4). Se
        completan con las ventanas de VS Code, que es como el usuario
        tiene los proyectos abiertos.

        Si una carpeta abierta no tiene proyecto en OpenCode (nunca se
        creó sesión, p. ej. `portafolio`), se da de alta una entrada
        ficticia: si no, ese botón no existiría.
        """
        # se quitan los ficticios de la vuelta anterior y se rehacen
        antes = set(self._fake)
        if self._fake:
            self.projects = [p for p in self.projects
                             if p.get("id") not in self._fake]
            self._fake = set()
        try:
            from .vsc import vscode_titles
            abiertos = vscode_titles()
        except Exception:
            return set()
        if not abiertos:
            return set()

        # Un mismo nombre puede tener DOS proyectos (C:\web2026\designed
        # está dado de alta con dos IDs distintos). Si se añadieran los
        # dos, esa ventana ocuparía DOS botones y, al haber 8 slots, el
        # último en orden (D:\) se quedaría SIN botón. Se queda uno solo:
        # el que ya tiene sesión o el que ya estaba en un botón.
        def puntuacion(pid):
            if by_project and pid in by_project:
                return 2                    # tiene sesión ahora mismo
            if pid in self.slot_project:
                return 1                    # ya salía en un botón
            return 0

        elegidos = {}                       # nombre de carpeta -> pid
        bases = set()
        for p in list(self.projects):
            b = _base(p.get("canonical") or "")
            if not b:
                continue
            bases.add(b.lower())
            if b.lower() not in abiertos:
                continue
            pid = p.get("id")
            prev = elegidos.get(b.lower())
            if prev is None or puntuacion(pid) > puntuacion(prev):
                elegidos[b.lower()] = pid
        pids = set(elegidos.values())

        # carpetas abiertas sin proyecto en OpenCode -> proyecto ficticio
        vsc = getattr(self.app, "integrations", {}).get("vsc")
        conf = getattr(vsc, "conf", None) or {}
        for f in (conf.get("folders") or []):
            b = _base(f)
            if not b or b.lower() not in abiertos or b.lower() in bases:
                continue
            pid = f.replace("/", "\\").rstrip("\\")
            self.projects.append({"id": pid, "canonical": pid, "vcs": ""})
            self._fake.add(pid)
            self._pid_dir[pid] = pid
            pids.add(pid)

        # un proyecto ficticio nuevo debe salir también en el desplegable
        # de asignación de slots del panel
        if self._fake != antes:
            self.app.post_ui(("opencode_projects", list(self.projects)))
        return pids

    def reload(self):
        """Recarga el estado y suelta los proyectos que YA NO están abiertos.

        Es lo que hace el botón «Recargar proyectos» del panel. Sin esto
        el reparto automático se quedaba con lo que hubo al arrancar: al
        cerrar un proyecto, su botón seguía ahí (con «sin actividad»)
        hasta reiniciar la app.

        Se olvida el reparto (`_auto_map`) y se descartan los slots cuyo
        proyecto no tiene sesión de OpenCode NI ventana de VS Code.
        """
        try:
            self.fetch_active()
            self._refresh_attention()
        except Exception as exc:
            self.log("recargar: %r" % exc)

        # el reparto automático se vuelve a calcular desde cero
        self._auto_map = {}

        # qué está abierto AHORA: sesiones vivas + ventanas de VS Code
        abiertos = set()
        for sid in (self.active | self.busy | self.attention):
            pid = self._resolve_session(sid)
            if pid:
                abiertos.add(pid)
        abiertos |= {p for p in self._open_pids() if p}

        fuera = []
        for i in range(SLOTS):
            pid = self.slot_project[i]
            if pid and pid not in abiertos:
                fuera.append(self._project_short(pid) or str(pid)[:16])
                self.slot_project[i] = None
                self.slot_done[i] = False
                self.slot_state[i] = "idle"
                self._painted[i] = ""
        self.log("recargar: %d proyecto(s) abierto(s)%s"
                 % (len(abiertos),
                    " · fuera: " + ", ".join(fuera) if fuera else ""))
        # force=True: repinta todo, incluso los slots que no cambian de
        # estado, para que el panel refleje el recálculo al instante
        self.refresh(force=True)

    def slot_folders(self):
        """Carpetas de los proyectos que ocupan los 8 slots (lista de arriba).

        Es lo que se ve en el panel fila a fila (P1..P8), y NO la lista de
        carpetas de la tarjeta de VS Code: «Recargar proyectos» abre ESTAS.

        Incluye los slots elegidos a mano en el desplegable (aunque el
        proyecto esté cerrado: se reescriben solos al refrescar) y los
        automáticos (los que tienen sesión de OpenCode o ventana de VS
        Code). El orden es el de los slots, para que P1 abra primero.
        """
        out, vistos = [], set()
        abiertos = getattr(self, "_by_project", {}) or {}
        for i in range(SLOTS):
            pid = self.slot_project[i]
            if not pid:
                continue
            # Solo los que están VIVOS (tienen sesión o ventana): un slot
            # FIJADO a mano de un proyecto cerrado no debe reabrirse solo
            # al pulsar «Recargar proyectos» — eso es lo que pasaba con
            # MantiGestor: seguía en la lista y cada recarga abría su
            # VS Code e intentaba arrancarlo.
            if pid not in abiertos:
                continue
            path = (self._pid_dir.get(pid) or str(pid)).replace("/", "\\")
            path = path.rstrip("\\")
            if not path or path.lower() in vistos:
                continue
            vistos.add(path.lower())
            out.append(path)
        return out

    def _carpeta(self, pid):
        """Carpeta (en minúsculas) de un proyecto.

        OpenCode puede dar **dos IDs para la MISMA carpeta** (`designed`
        aparece con `vcs=git` y sin vcs). Sin deducir la carpeta, las dos
        variantes ocupaban DOS filas: una «trabajando…» y otra «sin
        actividad».
        """
        if not pid:
            return ""
        path = (self._pid_dir.get(pid) or str(pid)).replace("/", "\\")
        return path.lower().rstrip("\\")

    def _mejor_pid(self, pid, by_project):
        """El ID de esa carpeta que tiene sesión ahora mismo.

        Si `designed` trabaja con el ID `0de9…` pero la fila guarda el
        `3bee…` (el mismo proyecto, otro alta), se devuelve el que trabaja
        para que la fila diga «trabajando…» y no «sin actividad».
        """
        c = self._carpeta(pid)
        if not c:
            return pid
        mejor, n_mejor = pid, len(by_project.get(pid) or ())
        for otro in by_project:
            if otro == pid or self._carpeta(otro) != c:
                continue
            n = len(by_project[otro] or ())
            if n > n_mejor:
                mejor, n_mejor = otro, n
        return mejor

    def _auto_assign(self, by_project, slots):
        """Asignación ESTABLE de proyectos a los slots en «(automático)».

        Antes se hacía `[p for p in by_project if p]` — el orden de un set
        de Python, que cambia entre refrescos. Por eso un proyecto podía
        pasar de un botón a otro («TERMINADO» salía en el botón de
        MantiJudicial cuando había terminado el de D:\\, o salía «D:» en
        DOS teclas a la vez).

        Reglas:
          * lo elegido **a mano** manda: ni su pid ni su carpeta (aunque
            venga con otro ID) se pueden asignar a otra fila — antes salía
            DOS veces («trabajando… D:» en dos teclas);
          * cada fila automática conserva SU proyecto **aunque su sesión
            desaparezca un momento** de la lista de activas (si no, al
            volver el proyecto se reasignaba a otro slot y el viejo seguía
            recordándolo → dos botones con el mismo nombre);
          * **una carpeta = una fila**: con dos IDs solo se usa el que
            tiene sesión;
          * los proyectos nuevos van a los primeros slots sin dueño;
          * el orden de reparto es siempre el mismo (orden de carpeta).
        """
        disponibles = sorted((p for p in by_project if p),
                            key=self._sort_key)
        nuevo = {}
        duenos = set()                 # pids ya en una fila
        carpetas = set()               # carpetas ya en una fila

        # 0) lo elegido A MANO ocupa su carpeta desde el principio
        for i in range(SLOTS):
            if i < len(slots) and slots[i]:
                duenos.add(slots[i])
                carpetas.add(self._carpeta(slots[i]))
                self._auto_map.pop(i, None)

        # 1) cada fila automática conserva SU proyecto, con sesión o sin ella
        for i in range(SLOTS):
            if i < len(slots) and slots[i]:
                continue                       # ya la ocupa lo manual
            prev = self._auto_map.get(i)
            if prev is None or prev in duenos:
                continue
            if self._is_ignored(prev):
                # era una carpeta de sistema: se suelta el botón
                continue
            c = self._carpeta(prev)
            if c and c in carpetas:
                continue                       # esa carpeta ya tiene fila
            elegido = self._mejor_pid(prev, by_project)
            if elegido in duenos:
                continue
            nuevo[i] = elegido
            duenos.add(elegido)
            carpetas.add(c)

        # 2) los proyectos sin botón van a los primeros slots libres, UNO
        #    por carpeta (dos IDs de la misma carpeta no llevan dos filas)
        libres = [i for i in range(SLOTS)
                  if i not in nuevo and not (i < len(slots) and slots[i])]
        restantes, vistas = [], set()
        for p in disponibles:
            elegido = self._mejor_pid(p, by_project)
            c = self._carpeta(elegido)
            if elegido in duenos or (c and (c in carpetas or c in vistas)):
                continue
            if c:
                vistas.add(c)
            restantes.append(elegido)
        for i, p in zip(libres, restantes):
            nuevo[i] = p
            duenos.add(p)
            carpetas.add(self._carpeta(p))

        self._auto_map = nuevo
        return nuevo

    def _recompute(self):
        by_project = {}
        huerfanas = set()
        descartadas = {}
        for sid in (self.active | self.busy | self.attention):
            pid = self._resolve_session(sid)
            if pid is None:
                # sesión sin carpeta conocida: NO se cuelga de un slot
                # (antes caía en by_project[None] y el primer botón libre
                # se encendía «trabajando…» sin decir proyecto)
                huerfanas.add(sid)
                continue
            if self._is_ignored(pid):
                # carpeta de sistema (raíz de usuario, C:\, Windows…):
                # no merece botón ni parpadeo
                descartadas.setdefault(pid, []).append(sid)
                continue
            by_project.setdefault(pid, set()).add(sid)
        if descartadas != self._descartadas:
            if descartadas:
                for pid, sids in descartadas.items():
                    self.log("descartado (carpeta de sistema): %s [%d "
                             "sesión(es)]" % (self._project_short(pid)
                                              or pid, len(sids)))
            self._descartadas = descartadas
        if huerfanas != self._huerfanas:
            if huerfanas:
                self.log("sesiones aún sin carpeta: %s"
                         % ", ".join(sorted(huerfanas)))
            self._huerfanas = huerfanas

        # proyectos ABiertos en VS Code que no están ejecutando: también
        # cuentan. Sin esto solo aparecían los que están en marcha
        # (`active` = {"type":"running"}) y los reposados no tenían botón.
        for pid in self._open_pids(by_project):
            if not pid or pid in by_project:
                continue
            if self._is_ignored(pid):
                continue               # carpeta de sistema: ya se registra
            by_project[pid] = set()     # sin sesión en marcha -> «sin actividad»

        self._by_project = by_project

        slots = self.conf.get("slots") or [""] * SLOTS
        auto = self._auto_assign(by_project, slots)
        states = []
        for i in range(SLOTS):
            pid = (slots[i] if i < len(slots) else None) or auto.get(i)
            if pid:
                # dos IDs para la misma carpeta: si una variante está
                # trabajando, es la que se pinta
                pid = self._mejor_pid(pid, by_project)
            if not pid or self._is_ignored(pid):
                # fila sin proyecto (o carpeta de sistema): se vacía.
                # ANTES se conservaba el valor viejo y la misma carpeta
                # salía DOS veces: una «trabajando…» y otra «sin actividad»
                if self.slot_project[i] is not None:
                    self.slot_done[i] = False
                self.slot_project[i] = None
                self._painted[i] = ""
                states.append("idle")
                continue
            members = by_project.get(pid, set())
            busy = members & self.busy
            # se RECUERDA aunque la sesión acabe: si no, al pulsar la
            # tecla de un proyecto «TERMINADO» no se sabría qué carpeta
            # abrir («no tiene carpeta asignada»)
            if self.slot_project[i] not in (None, pid):
                # el botón cambió de proyecto: el TERMINADO anterior
                # era del anterior, no de este (no se hereda)
                self.slot_done[i] = False
            self.slot_project[i] = pid

            if self.attention & members:
                raw = "attention"
            elif busy:
                raw = "running"
            elif members:
                raw = "open"
            else:
                raw = "idle"

            # acaba de dejar de ejecutar -> aviso TERMINADO
            if raw != "running" and self.slot_state[i] == "running":
                self.slot_done[i] = True
            if raw == "running":
                self.slot_done[i] = False

            if raw == "running":
                states.append("running")
            elif self.slot_done[i]:
                states.append("done")
            else:
                states.append(raw)

        # «No inventes»: una fila AUTOMÁTICA cuyo proyecto ya no está
        # abierto (ni sesión ni ventana) se vacía. Se hace DESPUÉS de
        # calcular los estados para no cazar la transición a TERMINADO,
        # que se marca justo en este mismo ciclo (si no, desaparecería
        # el parpadeo de «TERMINADO»).
        #
        # Lo FIJADO A MANO se respeta (sigue en su fila para que su
        # tecla siga funcionando), pero `_paint` no le pone nombre si no
        # está abierto: la lista solo enseña lo que hay de verdad.
        for i in range(SLOTS):
            if i < len(slots) and slots[i]:
                continue
            pid = self.slot_project[i]
            if not pid or pid in by_project:
                continue
            if self.slot_done[i] or states[i] in ("done", "running"):
                continue
            self.slot_project[i] = None
            self._painted[i] = ""

        self.slot_state = states
        return states

    def _project_short(self, pid):
        """Última carpeta del proyecto: 'C:\\web2026\\MantiJudicial' -> ..."""
        if not pid:
            return ""
        for p in self.projects:
            if p.get("id") == pid:
                path = p.get("canonical") or ""
                if path:
                    return path.rstrip("\\/").replace("/", "\\").split("\\")[-1]
        # el proyecto puede no estar en la lista (se creó después de
        # arrancar, o la lista se quedó corta): se usa la carpeta
        # recordada para no perder el nombre del botón
        path = self._pid_dir.get(pid) or ""
        if path:
            return path.rstrip("\\/").replace("/", "\\").split("\\")[-1]
        return ""

    def _paint(self, i, state):
        """Estados del LED del proyecto.

           apagado      -> no hay nada (reposo o sesión abierta sin ejecutar)
           respiración  -> hay una ejecución en marcha
           parpadeo     -> acaba de terminar (hasta que pulses la tecla)
        """
        slot = "project%d" % (i + 1)
        color = self.app.slot_color(slot)
        states = self.app.conf.get("states", {})
        label, level = "sin actividad", "off"

        if state == "running":
            # «si están ejecutándose que no se iluminen»
            mode = str(states.get("running", "off")).lower()
            if mode in ("off", "none", ""):
                self.app.set_owner_off(slot)
            else:
                self.app.set_owner(slot, color, mode)
            label, level = "trabajando…", "busy"
        elif state == "attention":
            # detenido esperando una respuesta: también cuenta como
            # «ha dejado de ejecutarse», así que parpadea
            self.app.set_owner(slot,
                               states.get("attention_color") or "#FFFFFF",
                               states.get("attention_mode", "blink"))
            label, level = "¡la IA te pregunta!", "warn"
        elif state == "done":
            # parpadea con el color asignado al slot (no uno fijo)
            self.app.set_owner(slot, color,
                               states.get("done_mode", "blink"))
            label, level = "TERMINADO", "error"
        else:
            self.app.set_owner_off(slot)
            if state == "open":
                label, level = "sesión abierta", "warn"

        # El nombre SOLO se muestra si el proyecto está realmente abierto
        # (o si hay un TERMINADO pendiente, para saber cuál fue). Si no,
        # una fila FIJADA a mano de un proyecto cerrado aparecía en la
        # lista como si estuviera abierto («no inventes»).
        pid = self.slot_project[i]
        name = ""
        if pid and (pid in (getattr(self, "_by_project", {}) or {})
                    or state == "done"):
            name = self._project_short(pid)
        # el nombre se muestra también en reposo: al pulsar la tecla que
        # parpadeaba el rótulo pasa a «sin actividad» y sin la carpeta no
        # se sabría qué proyecto había en ese botón
        if name:
            label = "%s · %s" % (label, name)
        self.app.post_ui(("status", "slot%d" % (i + 1), label, level))

    def clear_finished(self):
        for i in range(SLOTS):
            if self.slot_state[i] == "done":
                self.slot_done[i] = False
                self.slot_state[i] = "idle"
                self._painted[i] = ""
                self._paint(i, "idle")
                self.app.set_owner_off("project%d" % (i + 1))

    def refresh(self, force=False):
        self._recompute()
        for i, st in enumerate(self.slot_state):
            if force or st != self._painted[i]:
                self._painted[i] = st
                self._paint(i, st)

    # ----------------------------------------------------------------- hilo
    def run(self):
        if not self.enabled:
            self.status("desactivada", "off")
            return
        while not self.stopped():
            if self.discover():
                break
            self.status("sin servidor de OpenCode", "error")
            self.sleep(5)
        if self.stopped():
            return
        self.status("conectado " + self.base, "ok")
        if not self.projects:
            self.fetch_projects()
        self.log("%d proyectos en %s" % (len(self.projects), self.base))
        self.app.post_ui(("opencode_projects", self.projects))

        # Vigilante: aunque el SSE se quede mudo, el estado se refresca
        threading.Thread(target=self._watchdog_poll, daemon=True,
                         name="oc-poll").start()

        if not self._sse_loop():
            self._poll_loop()

    def _watchdog_poll(self):
        ciclos = 0
        while not self.stopped():
            self.fetch_active()
            # `active` viene de /api/session/active, que devuelve
            # {"type":"running"}: ES la fuente de «está ejecutando». Se
            # toma como busy para no depender solo del SSE (si un evento
            # se pierde, la sesión salía «sesión abierta» en vez de
            # «trabajando…»). Se limpia lo que ya no está en active para
            # que, al terminar, no se quede pegado como ejecutándose.
            if self.active:
                self.busy = set(self.active)
            try:
                # la lista de proyectos cambia (se crean carpetas nuevas):
                # se refresca para que ningún botón quede sin nombre
                ciclos += 1
                if ciclos % 20 == 0:        # ~1 min
                    self.fetch_projects(quiet=True)
                # permisos / formularios pendientes, aunque el SSE se quede mudo
                self._refresh_attention()
                self.refresh()
            except Exception as exc:
                self.log("refresco: %r" % exc)
            self.sleep(3)

    # ------------------------------------------------------------------ SSE
    def _sse_loop(self):
        r = self._get("/api/event", timeout=(6, 300), stream=True,
                      headers=self._sse_headers())
        if r is None or not r.ok:
            self.log("SSE no disponible (%s)"
                     % (r.status_code if r is not None else "sin conexión"))
            return False
        self.status("conectado (eventos) " + self.base, "ok")
        ev_type, data_lines = None, []
        try:
            for raw in r.iter_lines(decode_unicode=True):
                if self.stopped():
                    break
                if raw is None:
                    continue
                line = raw.rstrip("\r")
                if line == "":
                    if data_lines or ev_type:
                        try:
                            self._handle_sse(ev_type, "\n".join(data_lines))
                        except Exception as exc:
                            self.log("SSE: evento ilegible: %r" % exc)
                    ev_type, data_lines = None, []
                    continue
                if line.startswith(":"):
                    continue                     # keep-alive
                if line.startswith("event:"):
                    ev_type = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
        except Exception as exc:
            self.log("SSE cerrado: %r" % exc)
            return False
        finally:
            try:
                r.close()
            except Exception:
                pass
        return self.stopped()

    def _handle_sse(self, ev_type, text):
        """Forma real del evento:

            {"id":..., "created":..., "type":"session.reasoning.delta",
             "location":{"directory":"C:\\web2026\\MantiJudicial"},
             "data":{"sessionID":"ses_...", ...}}

        `location.directory` trae el proyecto en cada evento, así que no
        hace falta llamar a /api/session/{id} por cada uno.
        """
        if not text:
            return
        try:
            event = json.loads(text)
        except Exception:
            return
        if isinstance(event, str):
            try:
                event = json.loads(event)
            except Exception:
                return
        if not isinstance(event, dict):
            return

        etype = event.get("type") or ev_type or event.get("event")
        if not etype:
            return
        payload = event.get("data")
        if not isinstance(payload, dict):
            payload = event.get("properties") or event.get("payload") or {}
            if not isinstance(payload, dict):
                payload = {}
        sid = (payload.get("sessionID") or payload.get("session_id")
               or event.get("sessionID"))
        location = event.get("location") or {}
        directory = location.get("directory") if isinstance(location, dict) \
            else None

        if sid and directory:
            pid = self._project_from_dir(directory)
            if pid:
                self.session_project[sid] = pid

        if etype == EXEC_STARTED:
            if sid:
                self.active.add(sid)
                self.busy.add(sid)
                self.attention.discard(sid)
                self._resolve_session(sid)
                self.log("▶ ejecutando en %s" % (directory or sid))
            self.refresh()
            return
        if etype in (EXEC_OK, EXEC_FAIL, EXEC_INT):
            if sid:
                self.busy.discard(sid)
                self.active.discard(sid)
                self.attention.discard(sid)
                self.log("■ terminado (%s) en %s"
                         % (etype.rsplit(".", 1)[-1], directory or sid))
            self.refresh()
            return
        if etype == IDLE:
            if sid:
                self.busy.discard(sid)
            self.refresh()
            return
        if etype in WAIT_EVENTS:
            # permiso o formulario («opciones para seguir»): la sesión
            # está esperando TU respuesta -> parpadea
            self._refresh_attention()   # la API manda (fuente de verdad)
            if sid:
                if etype in (PERMISSION, FORM_CREATED):
                    # el evento puede adelantarse un instante a la API
                    self.attention.add(sid)
                    self._resolve_session(sid)
                else:
                    # respondido/cancelado: ya no espera nada
                    self.attention.discard(sid)
            self.refresh()
            return
        if etype in ("session.created", "session.deleted", "session.archived",
                     "session.moved", "session.renamed"):
            self.refresh()
            return

        # Prueba de que hay ejecución en marcha: si la sesión está
        # generando o usando herramientas, lo está. Se marca y se refresca
        # (con tope de 2 refresco/segundo) para que el panel no se quede
        # en «TERMINADO» mientras la IA sigue pensando.
        if sid and (etype.startswith("session.reasoning.")
                    or etype.startswith("session.text.")
                    or etype.startswith("session.step.")
                    or etype.startswith("session.tool.")):
            self.busy.add(sid)
            now = time.monotonic()
            if now - self._last_ev_refresh >= 0.5:
                self._last_ev_refresh = now
                try:
                    self.refresh()
                except Exception as exc:
                    self.log("refresco: %r" % exc)
            return

        # El resto (compaction, revert, usage…) no cambia el estado.

    # --------------------------------------------------------------- polling
    @staticmethod
    def _ids_from(payload):
        """sessionIDs de una respuesta de la API (lista, mapa u objeto)."""
        out = set()
        if isinstance(payload, dict):
            if payload.get("sessionID"):
                return {payload["sessionID"]}
            payload = payload.get("data", payload)
        if isinstance(payload, dict):
            if payload.get("sessionID"):
                return {payload["sessionID"]}
            payload = list(payload.values())
        if isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict):
                    s = item.get("sessionID") or item.get("session_id")
                    if s:
                        out.add(s)
        return out

    def _refresh_attention(self):
        """Sesiones esperando permiso O formulario («opciones»).

        Se consulta la API directamente: es la fuente de verdad y no
        depende de que el evento SSE llegue con sessionID. Si la API no
        responde, NO se toca lo que se sabía (no se apaga el aviso).
        """
        if not self.base:
            return
        ok = False
        perm, forms = set(), set()
        r = self._get("/api/permission/request", timeout=3)
        if r is not None and r.ok:
            ok = True
            try:
                perm = self._ids_from(r.json())
            except Exception:
                pass
        r = self._get("/api/form", timeout=3)
        if r is not None and r.ok:
            ok = True
            try:
                forms = self._ids_from(r.json())
            except Exception:
                pass
        if not ok:
            return                      # API caída: se conserva el aviso
        self.attention = perm | forms
        self._attn_api_perm, self._attn_api_form = perm, forms

    def _poll_loop(self):
        if self.base:
            self.status("conectado (sondeo) " + self.base, "warn")
        while not self.stopped():
            self.fetch_active()
            # sin eventos no sabemos si hay ejecución en marcha: se toma
            # «sesión viva» como aproximación y el rótulo lo dice
            self.busy = set(self.active)
            self._refresh_attention()
            self.refresh()
            self.sleep(1.5)
