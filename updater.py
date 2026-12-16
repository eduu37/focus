"""Versión de la app y aviso de actualizaciones.

La app consulta el último Release de GitHub y lo compara con APP_VERSION.
Si hay una versión más nueva, emite updateAvailable con la versión y el enlace de descarga.
"""
import json

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

# Cambia esta versión al publicar un Release nuevo (etiqueta tipo v1.1.0).
APP_VERSION = "1.1.0"

GITHUB_REPO = "eduu37/focus"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"
REQUEST_TIMEOUT_MS = 8000
USER_AGENT = "Focus-Updater"


def parse_version(text):
    """Convierte una etiqueta como 'v1.2.0' o '1.2' en una tupla de números."""
    raw = str(text or "").strip().lstrip("vV")
    parts = []
    for chunk in raw.split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def is_newer(latest, current):
    """True si latest es una versión más nueva que current."""
    new = parse_version(latest)
    cur = parse_version(current)
    if not new:
        return False
    size = max(len(new), len(cur))
    new += (0,) * (size - len(new))
    cur += (0,) * (size - len(cur))
    return new > cur


class UpdateChecker(QObject):
    """Consulta el último Release de GitHub sin bloquear la interfaz."""

    updateAvailable = Signal(str, str)  # etiqueta de versión, enlace de descarga
    upToDate = Signal(str)  # etiqueta de la versión más reciente

    def __init__(self, current_version=APP_VERSION, parent=None):
        super().__init__(parent)
        self.current_version = current_version
        self._manager = QNetworkAccessManager(self)
        self._busy = False

    def check(self):
        if self._busy:
            return False
        self._busy = True
        request = QNetworkRequest(QUrl(RELEASES_API))
        try:
            request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
            request.setRawHeader(b"Accept", b"application/vnd.github+json")
        except Exception:
            pass
        try:
            request.setTransferTimeout(REQUEST_TIMEOUT_MS)
        except Exception:
            pass
        try:
            reply = self._manager.get(request)
        except Exception:
            self._busy = False
            return False
        reply.finished.connect(lambda r=reply: self._on_finished(r))
        return True

    def _on_finished(self, reply):
        self._busy = False
        release = None
        try:
            err = reply.error()
            err_value = getattr(err, "value", err)
            if err_value in (0, getattr(QNetworkReply.NetworkError, "NoError", 0)):
                data = bytes(reply.readAll())
                release = json.loads(data.decode("utf-8", "replace"))
        except Exception:
            release = None
        finally:
            reply.deleteLater()
        if not isinstance(release, dict):
            return
        tag = str(release.get("tag_name") or "").strip()
        if not tag:
            return
        page = str(release.get("html_url") or "").strip() or RELEASES_PAGE
        download = page
        assets = release.get("assets")
        if isinstance(assets, list):
            exe = None
            zip_file = None
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                name = str(asset.get("name") or "").lower()
                url = str(asset.get("browser_download_url") or "")
                if not url:
                    continue
                if name.endswith(".exe") and exe is None:
                    exe = url
                elif name.endswith(".zip") and zip_file is None:
                    zip_file = url
            download = exe or zip_file or page
        if is_newer(tag, self.current_version):
            self.updateAvailable.emit(tag, download)
        else:
            self.upToDate.emit(tag)
