"""Caché y descarga asíncrona de favicons (v5).

Prueba primero DuckDuckGo y, si falla, Google S2 Favicons.
Los iconos se guardan en assets/favicons/ y se piden con User-Agent de navegador.
La descarga usa QNetworkAccessManager en el hilo de la interfaz, sin bloquearla.
"""
import re

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from config import DATA_DIR, migrate_legacy

FAVICONS_DIR = DATA_DIR / "assets" / "favicons"
FAVICON_URLS = (
    "https://icons.duckduckgo.com/ip3/{domain}.ico",
    "https://www.google.com/s2/favicons?domain={domain}&sz=64",
)
REQUEST_TIMEOUT_MS = 6000
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _safe_name(domain):
    safe = re.sub(r"[^a-z0-9.-]", "_", (domain or "").strip().lower())
    return safe.strip("._") or "site"


class FaviconManager(QObject):
    """Devuelve iconos desde caché; si faltan, los descarga en segundo plano."""

    loaded = Signal(str)  # emite el dominio cuando su icono ya está en caché

    def __init__(self, parent=None, cache_dir=None):
        super().__init__(parent)
        if cache_dir is None:
            migrate_legacy("assets/favicons")
        self.cache_dir = cache_dir or FAVICONS_DIR
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self._icons = {}
        self._attempted = set()
        self._pending = {}  # reply -> (domain, índice de URL)
        self._manager = None
        try:
            self._manager = QNetworkAccessManager(self)
            self._manager.finished.connect(self._on_finished)
        except Exception:
            self._manager = None

    def _cache_path(self, domain):
        return self.cache_dir / f"{_safe_name(domain)}.png"

    def icon(self, domain):
        """QIcon desde memoria o disco; si no existe, lanza la descarga y devuelve None."""
        domain = (domain or "").strip().lower()
        if not domain:
            return None
        if domain in self._icons:
            return self._icons[domain]
        path = self._cache_path(domain)
        if path.exists():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                icon = QIcon(pixmap)
                self._icons[domain] = icon
                return icon
        self.request(domain)
        return None

    def request(self, domain):
        domain = (domain or "").strip().lower()
        if not domain or self._manager is None:
            return False
        if domain in self._icons or domain in self._attempted or domain in self._pending:
            return False
        self._attempted.add(domain)
        return self._start_request(domain, 0)

    def _start_request(self, domain, index):
        if self._manager is None or index >= len(FAVICON_URLS):
            return False
        url = QUrl(FAVICON_URLS[index].format(domain=domain))
        request = QNetworkRequest(url)
        try:
            request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
        except Exception:
            pass
        try:
            request.setTransferTimeout(REQUEST_TIMEOUT_MS)
        except Exception:
            pass
        try:
            reply = self._manager.get(request)
        except Exception:
            return False
        self._pending[reply] = (domain, index)
        return True

    def _on_finished(self, reply):
        info = self._pending.pop(reply, None)
        domain, index = info if info else ("", 0)
        ok_http = True
        try:
            err = reply.error()
            err_value = getattr(err, "value", err)
            ok_http = err_value == 0
        except Exception:
            ok_http = False
        try:
            data = bytes(reply.readAll()) if ok_http else b""
        except Exception:
            data = b""
        reply.deleteLater()
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            if domain:
                icon = QIcon(pixmap)
                self._icons[domain] = icon
                try:
                    path = self._cache_path(domain)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    pixmap.save(str(path), "PNG")
                except Exception:
                    pass
                self.loaded.emit(domain)
            return
        # Falló esta fuente: probar la siguiente (DuckDuckGo -> Google).
        if domain and index + 1 < len(FAVICON_URLS):
            self._start_request(domain, index + 1)
