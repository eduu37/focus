"""Focus Guard 2.2 (v5): URLs de todas las pestañas (Historial + caché), Modo Compromiso y Lista Blanca.

Evalúa:
- la whitelist (procesos y URLs), que siempre se permite,
- los programas bloqueados (ejecutables como discord.exe),
- la URL completa del navegador (dominios, rutas como youtube.com/shorts y palabras clave).

Incluye utilidades para escanear ventanas y pestañas abiertas, y para ejecutar la acción
sobre la pestaña (Ctrl+W / Ctrl+Tab) o la app (minimizar / cerrar).
"""
import ctypes
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QThread, Signal

import win32api
import win32con
import win32gui
import win32process

try:
    import uiautomation as auto
except Exception:  # pragma: no cover - sin uiautomation solo queda el respaldo por título
    auto = None

from config import DATA_DIR, migrate_legacy

POLL_SECONDS = 0.35
MAX_TREE_NODES = 450
MAX_TAB_NODES = 1600
MAX_LISTED_TABS = 60
URL_CACHE_PATH = DATA_DIR / "url_cache.json"
URL_CACHE_LIMIT = 1500

# Bases de datos SQLite History (se leen sobre una copia temporal).
_LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
HISTORY_PATHS = {
    "brave.exe": os.path.join(_LOCALAPPDATA, "BraveSoftware", "Brave-Browser", "User Data", "Default", "History"),
    "chrome.exe": os.path.join(_LOCALAPPDATA, "Google", "Chrome", "User Data", "Default", "History"),
    "msedge.exe": os.path.join(_LOCALAPPDATA, "Microsoft", "Edge", "User Data", "Default", "History"),
}

# Palabras que delatan una ventana de navegación privada (Modo Compromiso).
PRIVATE_TITLE_WORDS = ("inc\u00f3gnito", "incognito", "inprivate", "privada", "private browsing")

_url_cache_lock = threading.Lock()

# En Modo Lista Blanca nunca se bloquean: este proceso, el escritorio/barra de tareas ni el Administrador de tareas.
ALWAYS_ALLOWED_APPS = frozenset(
    {
        "explorer.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "taskmgr.exe",
    }
)

_TAB_TITLE_SUFFIXES = (
    " - google chrome",
    " - chrome",
    " - brave",
    " - microsoft edge",
    " - mozilla firefox",
    " - firefox",
    " - chromium",
    " - opera",
    " - vivaldi",
)
_AUDIO_MARKS = ("\U0001f507", "\U0001f508", "\U0001f509", "\U0001f50a", "\U0001f514")
_AUDIO_SUFFIXES = (
    " - audio playing",
    " (audio playing)",
    " - reproduciendo audio",
    " (reproduciendo audio)",
)

BROWSER_NAMES = {
    "chrome.exe": "Chrome",
    "msedge.exe": "Edge",
    "brave.exe": "Brave",
    "firefox.exe": "Firefox",
}
BROWSER_PROCS = set(BROWSER_NAMES)
BROWSER_CLASSES = {
    "Chrome_WidgetWin_1",
    "MozillaWindowClass",
}

# Atajos que se envían con uiautomation.SendKeys tras asegurar el foco del navegador.
TAB_KEYS = {
    "close": "{Ctrl}w",
    "switch": "{Ctrl}{Tab}",
}

# Nombres (localizados) que suele tener la barra de direcciones de los navegadores.
ADDRESS_BAR_HINTS = (
    "address",
    "direcci",
    "search or type",
    "buscar o escribir",
    "search with",
    "enter address",
    "escribir direcci",
)

# Pistas extra para el respaldo por título cuando el dominio es muy corto.
TITLE_HINTS = {
    "x.com": ("twitter", " / x", "on x"),
}

_URL_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:[/:?#].*)?$", re.I)


def _process_name(pid):
    if not pid:
        return ""
    handle = None
    try:
        handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(1024)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(int(handle), 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1].lower()
    except Exception:
        pass
    finally:
        if handle is not None:
            try:
                win32api.CloseHandle(handle)
            except Exception:
                pass
    return ""


def _process_path(pid):
    """Ruta completa del ejecutable de un proceso (para extraer su icono nativo)."""
    if not pid:
        return ""
    handle = None
    try:
        handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        buf = ctypes.create_unicode_buffer(2048)
        size = ctypes.c_ulong(2048)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(int(handle), 0, buf, ctypes.byref(size)):
            return buf.value
    except Exception:
        pass
    finally:
        if handle is not None:
            try:
                win32api.CloseHandle(handle)
            except Exception:
                pass
    return ""


def clean_tab_title(name):
    """Limpia el título de una pestaña: quita sufijos del navegador e indicadores de audio."""
    text = str(name or "").strip()
    if not text:
        return ""
    low = text.lower()
    for prefix in ("uso de memoria de ", "memory saver: "):
        if low.startswith(prefix):
            text = text[len(prefix):].strip()
            low = text.lower()
            break
    changed = True
    while changed:
        changed = False
        for suffix in _TAB_TITLE_SUFFIXES:
            if low.endswith(suffix):
                text = text[: -len(suffix)].rstrip(" -\u2013\u2014")
                low = text.lower()
                changed = True
    for mark in _AUDIO_MARKS:
        text = text.replace(mark, "")
    low = text.lower()
    for suffix in _AUDIO_SUFFIXES:
        if low.endswith(suffix):
            text = text[: -len(suffix)].rstrip()
            low = text.lower()
    # Brave añade sufijos como ": fijado", ": reproducción de audio" o ": 294 MB".
    changed = True
    while changed:
        changed = False
        new = re.sub(
            r"\s*:\s*(?:fijado|pinned|reproducci[oó]n de audio|audio playing|\d+(?:[.,]\d+)?\s*[KMGT]?B)\s*$",
            "",
            text,
            flags=re.I,
        )
        if new != text:
            text = new.rstrip()
            changed = True
    return re.sub(r"\s+", " ", text).strip()


def _is_private_browser_title(title):
    low = (title or "").lower()
    return any(word in low for word in PRIVATE_TITLE_WORDS)


def _load_url_cache():
    migrate_legacy("url_cache.json")
    try:
        with open(URL_CACHE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v}
    except (OSError, ValueError):
        pass
    return {}


def _save_url_cache(updates):
    """Añade pares titulo_limpio -> url a url_cache.json sin perder los previos."""
    if not updates:
        return
    with _url_cache_lock:
        cache = _load_url_cache()
        cache.update(updates)
        if len(cache) > URL_CACHE_LIMIT:
            items = list(cache.items())[-URL_CACHE_LIMIT:]
            cache = dict(items)
        try:
            URL_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(URL_CACHE_PATH, "w", encoding="utf-8") as fh:
                json.dump(cache, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass


def _cache_lookup(cache, title):
    if not title:
        return ""
    if title in cache:
        return cache[title]
    low = title.lower()
    for key, value in cache.items():
        if key.lower() == low:
            return value
    return ""


def url_from_history(proc, title):
    """Busca la URL más reciente en la base SQLite History del navegador (sobre una copia temporal)."""
    title = clean_tab_title(title or "").strip()
    if not title:
        return ""
    db_path = HISTORY_PATHS.get((proc or "").lower(), "")
    if not db_path or not os.path.isfile(db_path):
        return ""
    temp_path = ""
    conn = None
    try:
        fd, temp_path = tempfile.mkstemp(prefix="focus_history_", suffix=".sqlite", dir=tempfile.gettempdir())
        os.close(fd)
        shutil.copy2(db_path, temp_path)
        conn = sqlite3.connect(temp_path)
        cur = conn.cursor()
        cur.execute(
            "SELECT url FROM urls WHERE title = ? AND url LIKE 'http%' ORDER BY last_visit_time DESC LIMIT 1",
            (title,),
        )
        row = cur.fetchone()
        if not row:
            cur.execute(
                "SELECT url FROM urls WHERE title LIKE ? AND url LIKE 'http%' ORDER BY last_visit_time DESC LIMIT 1",
                ("%" + title + "%",),
            )
            row = cur.fetchone()
        if row and row[0]:
            url = str(row[0])
            if url.lower().startswith(("http://", "https://")):
                return url
    except Exception:
        return ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass
    return ""


def _normalize_url(value):
    value = (value or "").strip()
    if not value:
        return ""
    if not value.startswith(("http://", "https://")):
        value = "https://" + value
    if _URL_RE.match(value):
        return value
    return ""


def _control_value(ctrl):
    """Lee el ValuePattern de un control (compatible con varias versiones de uiautomation)."""
    try:
        if hasattr(ctrl, "GetPattern") and hasattr(auto, "PatternId"):
            pattern = ctrl.GetPattern(auto.PatternId.ValuePattern)
            if pattern is not None:
                return (pattern.Value or "").strip()
        if hasattr(ctrl, "IsValuePatternAvailable") and ctrl.IsValuePatternAvailable():
            return (ctrl.GetValuePattern().Value or "").strip()
    except Exception:
        pass
    return ""


def _url_from_uia(hwnd):
    """Extrae la URL de la barra de direcciones con uiautomation."""
    if auto is None:
        return ""
    try:
        root = auto.ControlFromHandle(hwnd)
    except Exception:
        return ""
    if root is None:
        return ""

    edit_candidate = ""
    queue = [root]
    visited = 0
    while queue and visited < MAX_TREE_NODES:
        ctrl = queue.pop(0)
        visited += 1
        try:
            type_name = ctrl.ControlTypeName
        except Exception:
            type_name = ""
        if type_name == "DocumentControl":
            # No entrar al contenido de la página: es enorme y las pestañas de fondo
            # también exponen su URL (falsos positivos).
            continue
        if type_name == "EditControl":
            url = _normalize_url(_control_value(ctrl))
            if url:
                try:
                    name = (ctrl.Name or "").lower()
                except Exception:
                    name = ""
                if any(token in name for token in ADDRESS_BAR_HINTS):
                    # La barra de direcciones ya apareció: no hace falta seguir recorriendo el árbol.
                    return url
                if not edit_candidate:
                    edit_candidate = url
            continue
        try:
            queue.extend(ctrl.GetChildren())
        except Exception:
            pass
    return edit_candidate


def _host_from_url(url):
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        host = ""
    if not host:
        match = re.match(r"^(?:[a-z][a-z0-9+.-]*://)?([^/:?#]+)", url.strip().lower())
        host = match.group(1) if match else ""
    return host


def _rule_matches(rule, host, path, query, title_l, has_url):
    """Evalúa una regla (dominio, dominio/ruta o palabra clave) contra la URL o el título."""
    if "." not in rule and "/" not in rule:
        # Palabra clave: se busca en el título y en la URL completa.
        if rule in title_l:
            return True
        if has_url and rule in (host + path + ("?" + query if query else "")):
            return True
        return False

    r_host, _, r_path = rule.partition("/")
    if not has_url:
        base = r_host.split(".")[0]
        hints = [r_host]
        if len(base) >= 4:
            hints.append(base)
        hints.extend(TITLE_HINTS.get(r_host, ()))
        if r_path:
            hints.append(r_path.split("/")[-1])
        return any(hint in title_l for hint in hints if hint)

    if not (host == r_host or host.endswith("." + r_host)):
        return False
    if not r_path:
        return True
    prefix = "/" + r_path
    if not path.startswith(prefix):
        return False
    # "youtube.com/shorts" coincide con /shorts y /shorts/..., pero no con /shortsomething.
    return len(path) == len(prefix) or path[len(prefix)] == "/"


def _is_app_rule(rule):
    text = str(rule or "").strip().lower()
    return text.endswith(".exe") or "\\" in text


def site_rules(rules):
    """Quita de una lista mixta las reglas de programas (.exe); deja solo páginas y palabras clave."""
    return [rule for rule in (rules or ()) if not _is_app_rule(rule)]


def match_url(url, title, rules):
    """Devuelve la primera regla de `rules` que coincide con la URL (o el título si falta URL)."""
    url = (url or "").strip()
    host = _host_from_url(url)
    path = "/"
    query = ""
    has_url = bool(host)
    if has_url:
        try:
            parsed = urlparse(url if "://" in url else "https://" + url)
            path = (parsed.path or "/").lower()
            query = (parsed.query or "").lower()
        except ValueError:
            path = "/"
        if not path.startswith("/"):
            path = "/" + path
    title_l = (title or "").lower()
    for raw in site_rules(rules):
        rule = str(raw).strip().lower()
        if not rule:
            continue
        if _rule_matches(rule, host, path, query, title_l, has_url):
            return rule
    return ""


def match_app(proc, rules):
    """Devuelve la primera regla de ejecutables que coincide con el proceso activo."""
    proc = (proc or "").strip().lower()
    if not proc:
        return ""
    for raw in rules or ():
        rule = str(raw).strip().lower()
        if not rule:
            continue
        name = rule.replace("\\", "/").rsplit("/", 1)[-1]
        if not name.endswith(".exe"):
            name += ".exe"
        if proc == name:
            return rule
    return ""


def minimize_window(hwnd):
    try:
        if hwnd and win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd):
            if win32gui.IsIconic(hwnd):
                return True
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            return True
    except Exception:
        pass
    return False


def close_window(hwnd):
    """Pide cerrar la ventana (equivale a pulsar la X)."""
    try:
        if hwnd and win32gui.IsWindow(hwnd):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            return True
    except Exception:
        pass
    return False


def focus_window(hwnd):
    """Trae una ventana al frente y le da el foco. Devuelve True si quedó en primer plano."""
    try:
        if not hwnd or not win32gui.IsWindow(hwnd):
            return False
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        if win32gui.GetForegroundWindow() == hwnd:
            return True
        foreground = win32gui.GetForegroundWindow()
        current_tid = win32api.GetCurrentThreadId()
        foreground_tid = win32process.GetWindowThreadProcessId(foreground)[0] if foreground else 0
        attached = False
        if foreground_tid and foreground_tid != current_tid:
            attached = bool(win32process.AttachThreadInput(foreground_tid, current_tid, True))
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        finally:
            if attached:
                win32process.AttachThreadInput(foreground_tid, current_tid, False)
        return win32gui.GetForegroundWindow() == hwnd
    except Exception:
        return False


def send_tab_action(action):
    """Envía {Ctrl}w (cerrar pestaña) o {Ctrl}{Tab} (cambiar pestaña) a la ventana activa."""
    key = TAB_KEYS.get(action, "")
    if not key or auto is None:
        return False
    try:
        auto.SendKeys(key, waitTime=0.05)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------- escaneo de abiertos
def list_open_windows(exclude_pid=None):
    """Ventanas visibles con título: un elemento por ejecutable [{exe, title, hwnd, path}]."""
    found = []

    def enum(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return True
            if win32gui.GetWindow(hwnd, win32con.GW_OWNER):
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if exclude_pid and pid == exclude_pid:
                return True
            proc = _process_name(pid)
            if proc:
                found.append({"exe": proc, "title": title, "hwnd": hwnd, "path": _process_path(pid)})
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(enum, None)
    except Exception:
        pass

    # Un elemento por ejecutable, conservando el título más descriptivo.
    best = {}
    for item in found:
        exe = item["exe"]
        current = best.get(exe)
        if current is None or len(item["title"]) > len(current["title"]):
            best[exe] = item
    return sorted(best.values(), key=lambda it: it["exe"])


def _tabs_from_uia(hwnd):
    """Lista los controles de pestaña (TabItem) de una ventana de navegador."""
    tabs = []
    if auto is None:
        return tabs
    try:
        root = auto.ControlFromHandle(hwnd)
    except Exception:
        return tabs
    if root is None:
        return tabs
    queue = [root]
    visited = 0
    while queue and visited < MAX_TAB_NODES:
        ctrl = queue.pop(0)
        visited += 1
        try:
            type_name = ctrl.ControlTypeName
        except Exception:
            type_name = ""
        if type_name == "DocumentControl":
            continue
        if type_name == "TabItemControl":
            try:
                name = clean_tab_title(ctrl.Name or "")
            except Exception:
                name = ""
            selected = False
            try:
                pattern = ctrl.GetPattern(auto.PatternId.SelectionItemPattern)
                if pattern is not None:
                    selected = bool(pattern.IsSelected)
            except Exception:
                pass
            if name:
                tabs.append({"title": name, "selected": selected})
            continue
        try:
            queue.extend(ctrl.GetChildren())
        except Exception:
            pass
    return tabs


def _browser_windows():
    windows = []

    def enum(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd):
                title = (win32gui.GetWindowText(hwnd) or "").strip()
                if title:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    proc = _process_name(pid)
                    if proc in BROWSER_PROCS:
                        windows.append((hwnd, title, proc))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(enum, None)
    except Exception:
        pass
    return windows


def find_browser_window():
    """Devuelve el hwnd de un navegador: la ventana activa si es navegador; si no, la primera visible."""
    try:
        foreground = win32gui.GetForegroundWindow()
        if foreground and win32gui.IsWindowVisible(foreground):
            _, pid = win32process.GetWindowThreadProcessId(foreground)
            if _process_name(pid) in BROWSER_PROCS:
                return foreground
    except Exception:
        pass
    found = {"hwnd": 0}

    def enum(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and (win32gui.GetWindowText(hwnd) or "").strip():
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if _process_name(pid) in BROWSER_PROCS:
                    found["hwnd"] = hwnd
                    return False
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(enum, None)
    except Exception:
        pass
    return found["hwnd"]


def list_browser_tabs():
    """Pestañas de los navegadores abiertos: [{browser, title, url, selected}].

    La pestaña activa usa la URL de la barra de direcciones. Las demás consultan primero
    url_cache.json y luego la base SQLite History del navegador (sobre una copia temporal).
    """
    cache = _load_url_cache()
    updates = {}
    result = []

    def resolve(proc, title, active_url=""):
        title = clean_tab_title(title or "")
        if active_url:
            url = _normalize_url(active_url) or active_url.strip()
            if title:
                updates[title] = url
            return url
        url = _cache_lookup(cache, title)
        if not url and title:
            url = url_from_history(proc, title)
        url = _normalize_url(url) or (url or "").strip()
        if url and title and title not in updates:
            updates[title] = url
        return url

    for hwnd, window_title, proc in _browser_windows():
        browser = BROWSER_NAMES.get(proc, proc)
        active_url = _url_from_uia(hwnd)
        tab_items = _tabs_from_uia(hwnd)
        if not tab_items:
            title = clean_tab_title(window_title) or window_title
            full_url = resolve(proc, title, active_url)
            result.append({"browser": browser, "title": title, "url": full_url, "full_url": full_url})
            continue
        any_selected = any(tab["selected"] for tab in tab_items)
        if not any_selected:
            title_l = clean_tab_title(window_title).lower()
            for tab in tab_items:
                if tab["title"] and title_l.startswith(tab["title"].lower()):
                    tab["selected"] = True
                    any_selected = True
                    break
            if not any_selected and len(tab_items) == 1:
                tab_items[0]["selected"] = True
        for tab in tab_items:
            title = tab["title"]
            url = resolve(proc, title, active_url if tab["selected"] else "")
            result.append(
                {
                    "browser": browser,
                    "title": title,
                    "url": url,
                    "full_url": url,
                    "selected": bool(tab["selected"]),
                }
            )
        if len(result) >= MAX_LISTED_TABS:
            break
    if updates:
        _save_url_cache(updates)
    return result[:MAX_LISTED_TABS]


class OpenItemsScanner(QThread):
    """Escanea en segundo plano programas abiertos y pestañas de navegador."""

    scanned = Signal(list, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False

    def stop(self):
        self._running = False

    def run(self):
        self._running = True
        windows = []
        try:
            windows = list_open_windows(exclude_pid=os.getpid())
        except Exception:
            windows = []
        tabs = []
        if auto is not None and self._running:
            try:
                with auto.UIAutomationInitializerInThread():
                    tabs = list_browser_tabs()
            except Exception:
                tabs = []
        self.scanned.emit(windows, tabs)


# ---------------------------------------------------------------------- hilo de vigilancia
class FocusGuard(QThread):
    """Hilo que comprueba cada 1.5 s la ventana activa mientras el enfoque está corriendo."""

    # activo, regla coincidente, url/título/proceso, hwnd de la ventana, tipo ("app" | "tab")
    distractionChanged = Signal(bool, str, str, object, str)

    def __init__(
        self, blocked_sites=None, blocked_apps=None, whitelist=None, mode="blacklist", commitment=False, parent=None
    ):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._sites = list(blocked_sites or [])
        self._apps = list(blocked_apps or [])
        self._whitelist = list(whitelist or [])
        self._mode = mode if mode in ("blacklist", "whitelist") else "blacklist"
        self._commitment = bool(commitment)
        self._running = False
        self._active = False
        self._matched = ""
        self._current_title = ""
        self._active_title = ""

    def set_rules(self, blocked_sites, blocked_apps, whitelist, mode=None, commitment=None):
        with self._lock:
            self._sites = list(blocked_sites or [])
            self._apps = list(blocked_apps or [])
            self._whitelist = list(whitelist or [])
            if mode in ("blacklist", "whitelist"):
                self._mode = mode
            if commitment is not None:
                self._commitment = bool(commitment)

    def set_commitment(self, enabled):
        with self._lock:
            self._commitment = bool(enabled)

    def set_blocked_sites(self, sites):
        with self._lock:
            self._sites = list(sites or [])

    def forget_state(self):
        """Olvida la última detección para que el próximo sondeo vuelva a informar."""
        self._active = False
        self._matched = ""

    def stop(self):
        self._running = False

    def run(self):
        self._running = True
        self._active = False
        self._matched = ""
        if auto is not None:
            try:
                with auto.UIAutomationInitializerInThread():
                    self._loop()
                return
            except Exception:
                pass
        self._loop()

    def _loop(self):
        while self._running:
            started = time.monotonic()
            try:
                self._check_once()
            except Exception:
                self._emit(False, "", "", 0, "")
            # La extracción UIA puede tardar; se descuenta del intervalo de 1.5 s.
            wait = max(0.2, POLL_SECONDS - (time.monotonic() - started))
            deadline = time.monotonic() + wait
            while self._running and time.monotonic() < deadline:
                self.msleep(100)

    def _check_once(self):
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd or not win32gui.IsWindowVisible(hwnd):
            self._emit(False, "", "", 0, "")
            return

        try:
            cls = win32gui.GetClassName(hwnd) or ""
            title = win32gui.GetWindowText(hwnd) or ""
        except Exception:
            self._emit(False, "", "", 0, "")
            return
        self._current_title = title

        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc = _process_name(pid)
        with self._lock:
            sites = list(self._sites)
            apps = list(self._apps)
            whitelist = list(self._whitelist)
            mode = self._mode
            commitment = self._commitment

        # Protección anti-bloqueo: este proceso y el escritorio/barra de tareas siempre se permiten.
        if pid == os.getpid() or (proc and proc in ALWAYS_ALLOWED_APPS):
            self._emit(False, "", "", 0, "")
            return

        if proc:
            is_browser = proc in BROWSER_PROCS
        else:
            is_browser = cls in BROWSER_CLASSES

        # Modo Compromiso: no se permiten ventanas de navegación privada durante el enfoque.
        if commitment and is_browser and _is_private_browser_title(title):
            self._emit(True, "ventana privada", title, hwnd, "private")
            return

        if mode == "whitelist":
            self._check_whitelist(proc, is_browser, hwnd, title, whitelist)
            return

        # Excepciones: un ejecutable permitido nunca se bloquea.
        if proc and match_app(proc, whitelist):
            self._emit(False, "", "", 0, "")
            return

        # Programas bloqueados (funciona con cualquier app, no solo navegadores).
        app_matched = match_app(proc, apps)
        if app_matched:
            self._emit(True, app_matched, proc, hwnd, "app")
            return

        if not is_browser or not sites:
            self._emit(False, "", "", 0, "")
            return

        url = _url_from_uia(hwnd)
        if not url and self._active and self._matched:
            # La lectura UIA falló de forma momentánea. Si el título de la ventana cambió,
            # el usuario ya cambió de pestaña: se cancela la alerta en vez de conservarla.
            if self._active_title and title != self._active_title:
                self._emit(False, "", "", 0, "")
            return
        if match_url(url, title, whitelist):
            self._emit(False, "", "", 0, "")
            return
        matched = match_url(url, title, site_rules(sites))
        self._emit(bool(matched), matched, url or title, hwnd, "tab" if matched else "")

    def _check_whitelist(self, proc, is_browser, hwnd, title, whitelist):
        """Modo Lista Blanca: solo se permite lo que coincide con la lista de permitidos."""
        if is_browser:
            url = _url_from_uia(hwnd)
            if not url and self._active and self._matched:
                # La lectura UIA falló de forma momentánea. Si el título cambió, se cancela la alerta.
                if self._active_title and title != self._active_title:
                    self._emit(False, "", "", 0, "")
                return
            allowed_sites = site_rules(whitelist)
            if match_url(url, title, allowed_sites):
                self._emit(False, "", "", 0, "")
                return
            clean_title = clean_tab_title(title)
            if url:
                detail = url
                matched = _host_from_url(url) or "pestaña"
            else:
                detail = clean_title or title
                matched = (clean_title or title)[:40] or "pestaña"
            self._emit(True, matched, detail, hwnd, "tab")
            return
        if proc and match_app(proc, whitelist):
            self._emit(False, "", "", 0, "")
            return
        self._emit(True, proc or "programa", proc or title, hwnd, "app")

    def _emit(self, active, matched, detail, hwnd, kind=""):
        if active == self._active and matched == self._matched:
            return
        self._active = active
        self._matched = matched
        if active:
            self._active_title = self._current_title
        self.distractionChanged.emit(active, matched, detail, hwnd, kind)
