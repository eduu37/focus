"""Widget flotante v6: interfaz limpia, reglas unificadas, perfiles con auto-guardado y modo píldora."""
import math
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QFileInfo,
    QPoint,
    QPointF,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileIconProvider,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QApplication,
)

from config import (
    BLOCK_PRESETS,
    BREAK_OPTIONS,
    FOCUS_OPTIONS,
    LIMITS,
    PILL_OPACITY_MIN,
    TIME_PRESETS,
    clean_apps,
    clean_hotkey,
    clean_sites,
    clean_whitelist,
)
from favicons import FaviconManager
from guard import OpenItemsScanner, match_app, match_url
from i18n import get_language, set_language, tr, weekday_label
import theme
from updater import APP_VERSION

WIDGET_WIDTH = 360
PILL_WIDTH = 124
PILL_GOAL_WIDTH = 246
PILL_HEIGHT = 38
CARD_RADIUS = 20.0
GUARD_PAGE_HEIGHT = 430
HOLD_MS = 2000  # tiempo de pulsación para pausar o reiniciar con el Modo Compromiso activo

BG_COLOR = QColor("#16181d")
BG_ALERT = QColor("#2b1316")
BG_WARN = QColor("#241c10")
BORDER_COLOR = QColor("#2a2f3a")
BORDER_ALERT = QColor("#ff4d4f")
BORDER_WARN = QColor("#ffb020")

DOT_COLORS = {
    "alert": "#ff5a5f",
    "warn": "#ffb020",
    "break": "#ff8a5c",
    "running": "#6c8cff",
    "paused": "#8b93a3",
    "idle": "#4d5568",
}

def format_time(seconds):
    total = int(math.ceil(max(0.0, float(seconds))))
    return f"{total // 60:02d}:{total % 60:02d}"


def format_focus_minutes(minutes):
    total = int(round(max(0.0, float(minutes))))
    hours, mins = divmod(total, 60)
    if hours:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"

class HotkeyButton(QPushButton):
    """Botón que captura un atajo al pulsarlo (por ejemplo Ctrl+Alt+S)."""

    hotkeyCaptured = Signal(str)

    def __init__(self, combo="", parent=None):
        super().__init__(parent)
        self._combo = str(combo or "")
        self._capturing = False
        self.setObjectName("chip")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumWidth(112)
        self.clicked.connect(self._begin_capture)
        self._refresh_text()

    def combo(self):
        return self._combo

    def set_combo(self, combo):
        self._capturing = False
        self._combo = str(combo or "")
        self._refresh_text()

    def _refresh_text(self):
        self.setText(tr("Presiona el atajo…") if self._capturing else self._combo)

    def _begin_capture(self):
        if self._capturing:
            return
        self._capturing = True
        self._refresh_text()
        self.setFocus(Qt.OtherFocusReason)
        self.grabKeyboard()

    def _finish(self, combo=None):
        was_capturing = self._capturing
        self._capturing = False
        if was_capturing:
            self.releaseKeyboard()
        if combo is not None:
            self._combo = combo
        self._refresh_text()
        if combo is not None:
            self.hotkeyCaptured.emit(self._combo)

    @staticmethod
    def _key_name(key):
        def code(name):
            value = getattr(Qt, name)
            return int(getattr(value, "value", value))

        if code("Key_A") <= key <= code("Key_Z"):
            return chr(key)
        if code("Key_0") <= key <= code("Key_9"):
            return chr(key)
        if code("Key_F1") <= key <= code("Key_F12"):
            return f"F{key - code('Key_F1') + 1}"
        return None

    def keyPressEvent(self, event):
        if not self._capturing:
            super().keyPressEvent(event)
            return
        key = int(event.key())
        escape = int(getattr(Qt.Key_Escape, "value", Qt.Key_Escape))
        if key == escape:
            self._finish(None)
            return
        mods = event.modifiers()
        parts = []
        if mods & Qt.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.AltModifier:
            parts.append("Alt")
        if mods & Qt.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.MetaModifier:
            parts.append("Win")
        name = self._key_name(key)
        if not name or not any(part in ("Ctrl", "Alt", "Win") for part in parts):
            self._finish(None)
            return
        combo = clean_hotkey("+".join(parts + [name]), "")
        self._finish(combo or None)

    def focusOutEvent(self, event):
        if self._capturing:
            self._finish(None)
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        if self._capturing:
            self._finish(None)
            event.accept()
            return
        super().mousePressEvent(event)


class WeekChart(QWidget):
    """Gráfico de barras del enfoque de los últimos 7 días."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._week = []
        self.setFixedHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_week(self, week):
        data = []
        for item in week or []:
            if not isinstance(item, dict):
                continue
            try:
                minutes = max(0.0, float(item.get("minutes", 0)))
            except (TypeError, ValueError):
                minutes = 0.0
            data.append((str(item.get("date", "")), minutes))
        self._week = data
        self.update()

    def paintEvent(self, event):
        if not self._week:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        width = float(self.width())
        height = float(self.height())
        count = len(self._week)
        col_w = width / count
        top = 16.0
        bottom = 18.0
        chart_h = max(10.0, height - top - bottom)
        max_minutes = max([m for _d, m in self._week] + [1.0])
        bar_w = min(18.0, col_w * 0.46)
        for i, (day, minutes) in enumerate(self._week):
            cx = col_w * i + col_w / 2.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.c("chart_empty")))
            painter.drawRoundedRect(QRectF(cx - bar_w / 2.0, top, bar_w, chart_h), 4.0, 4.0)
            if minutes > 0:
                bar_h = max(4.0, chart_h * (minutes / max_minutes))
                painter.setBrush(QColor(theme.c("light") if i == count - 1 else theme.c("accent")))
                painter.drawRoundedRect(
                    QRectF(cx - bar_w / 2.0, top + chart_h - bar_h, bar_w, bar_h), 4.0, 4.0
                )
                font = QFont("Segoe UI")
                font.setPixelSize(9)
                font.setWeight(QFont.DemiBold)
                painter.setFont(font)
                painter.setPen(QColor(theme.c("update_text")))
                painter.drawText(
                    QRectF(cx - col_w / 2.0, 0, col_w, top - 2),
                    Qt.AlignHCenter | Qt.AlignBottom,
                    format_focus_minutes(minutes),
                )
            label = day
            try:
                label = weekday_label(datetime.strptime(day, "%Y-%m-%d").weekday())
            except (TypeError, ValueError):
                pass
            font = QFont("Segoe UI")
            font.setPixelSize(9)
            painter.setFont(font)
            painter.setPen(QColor(theme.c("update_text") if i == count - 1 else theme.c("caption")))
            painter.drawText(
                QRectF(cx - col_w / 2.0, height - bottom + 3, col_w, bottom - 3),
                Qt.AlignHCenter | Qt.AlignTop,
                label,
            )
        painter.end()


def make_app_icon(size=64):
    """Ícono de la app y de la bandeja del sistema, dibujado en código."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.24, size * 0.24)
    painter.fillPath(path, QColor(theme.c("bg")))
    painter.setPen(QPen(QColor(theme.c("accent")), size * 0.06))
    painter.drawPath(path)
    center = size / 2.0
    radius = size * 0.22
    ring_rect = QRectF(center - radius, center - radius, 2 * radius, 2 * radius)
    painter.setPen(QPen(QColor(theme.c("accent")), size * 0.085, Qt.SolidLine, Qt.RoundCap))
    painter.drawArc(ring_rect, 90 * 16, -290 * 16)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(theme.c("text")))
    dot = size * 0.06
    painter.drawEllipse(QRectF(center - dot, center - dot, 2 * dot, 2 * dot))
    painter.end()
    return QIcon(pixmap)


def _short(text, limit):
    text = str(text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def normalize_url(url):
    """Normaliza siempre la URL con esquema antes de extraer dominio o ruta."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw


def _host_path(url):
    """Devuelve (host, ruta) a partir de la URL completa normalizada."""
    raw = normalize_url(url)
    if not raw:
        return "", ""
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").strip("/").lower()
    except ValueError:
        host, path = "", ""
    if host.startswith("www."):
        host = host[4:]
    return host, path


def _title_keyword(title):
    """Deriva una palabra clave razonable del título de una pestaña sin URL."""
    text = (title or "").strip().lower()
    for suffix in (
        " - google chrome",
        " - brave",
        " - microsoft edge",
        " - mozilla firefox",
        " - chromium",
    ):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    text = text.strip()
    # Brave antepone "Uso de memoria de " al título de pestañas suspendidas.
    for prefix in ("uso de memoria de ", "memory saver: "):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    if " - " in text:
        head = text.split(" - ", 1)[0].strip()
        if len(head) >= 4:
            text = head
    text = text.lstrip("(0123456789) ").strip()
    if len(text) < 4:
        return ""
    return text[:40].strip()


_EXE_ICONS = {}
_BROWSER_ICONS = {}
_BROWSER_STYLE = {
    "Chrome": ("#f2c14e", "#1f2430"),
    "Edge": ("#3aa6a0", "#0e1a1a"),
    "Brave": ("#ff7a59", "#1a0f0c"),
    "Firefox": ("#ff9d3c", "#1a1208"),
}


def exe_icon(path):
    """Icono nativo de Windows de un ejecutable (con caché en memoria)."""
    if not path:
        return None
    if path in _EXE_ICONS:
        return _EXE_ICONS[path]
    icon = None
    try:
        if Path(path).exists():
            icon = QFileIconProvider().icon(QFileInfo(path))
            if icon is not None and icon.isNull():
                icon = None
    except Exception:
        icon = None
    _EXE_ICONS[path] = icon
    return icon


def browser_fallback_icon(browser, size=16):
    """Icono de respaldo del navegador (círculo con su inicial)."""
    key = (browser, size)
    if key in _BROWSER_ICONS:
        return _BROWSER_ICONS[key]
    color, fg = _BROWSER_STYLE.get(browser, (theme.c("accent"), "#0b0e14"))
    letter = (browser or "?")[:1].upper() or "?"
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(QRectF(0.5, 0.5, size - 1.0, size - 1.0))
    painter.setPen(QColor(fg))
    font = QFont("Segoe UI")
    font.setPixelSize(int(size * 0.62))
    font.setWeight(QFont.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, letter)
    painter.end()
    icon = QIcon(pixmap)
    _BROWSER_ICONS[key] = icon
    return icon


_CLEAR_ICON = None
_CLEAR_ICON_BG = None


def clear_button_icon():
    """Icono de X para el botón de limpiar de los campos de texto (se adapta al fondo)."""
    global _CLEAR_ICON, _CLEAR_ICON_BG
    if _CLEAR_ICON is None or _CLEAR_ICON_BG != theme.current_background():
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(theme.c("text")), 3.2)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawLine(9, 9, 23, 23)
        painter.drawLine(23, 9, 9, 23)
        painter.end()
        _CLEAR_ICON = QIcon(pixmap)
        _CLEAR_ICON_BG = theme.current_background()
    return _CLEAR_ICON


def enable_clear_button(edit):
    """Activa el botón de limpiar y le pone una X blanca visible en tema oscuro."""
    edit.setClearButtonEnabled(True)
    button = edit.findChild(QToolButton)
    if button is not None:
        button.setIcon(clear_button_icon())
        button.setIconSize(QSize(14, 14))


STYLE = """
QLabel { color: #eef1f6; font-family: 'Segoe UI'; background: transparent; }
QPushButton { font-family: 'Segoe UI'; }
QWidget#page { background: transparent; }
QStackedWidget { background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 2px 0; }
QScrollBar::handle:vertical { background: #2b3242; border-radius: 3px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 0px; background: transparent; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QAbstractScrollArea { background: transparent; }
QPushButton#chip {
    background: transparent; color: #8b93a3; border: 1px solid #2b303c;
    border-radius: 12px; padding: 3px 9px; font-size: 11px; min-height: 18px;
}
QPushButton#chip:hover { color: #c9d1e0; border-color: #3b4250; }
QPushButton#chip:checked { background: #222a3f; color: #e3e9ff; border: 1px solid #6c8cff; }
QPushButton#chip:disabled { color: #4d5568; border-color: #232833; }
QPushButton#chip::menu-indicator { image: none; width: 0px; }
QPushButton#primary {
    background: #6c8cff; color: #0b0e14; border: none; border-radius: 14px;
    padding: 9px 12px; font-size: 13px; font-weight: 600;
}
QPushButton#primary:hover { background: #7f9bff; }
QPushButton#primary:pressed { background: #5a7af0; }
QPushButton#ghost {
    background: transparent; color: #c3cad8; border: 1px solid #2b303c;
    border-radius: 14px; padding: 9px 14px; font-size: 13px;
}
QPushButton#ghost:hover { border-color: #3b4250; color: #eef1f6; }
QProgressBar#holdBar { background: transparent; border: none; }
QProgressBar#holdBar::chunk { background: #ff5a5f; border-radius: 2px; }
QPushButton#icon {
    background: transparent; color: #6f7787; border: none; font-size: 14px; padding: 2px 4px;
}
QPushButton#icon:hover { color: #eef1f6; }
QPushButton#tab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    color: #8b93a3; font-size: 11px; padding: 6px 2px;
}
QPushButton#tab:hover { color: #c9d1e0; }
QPushButton#tab:checked { color: #eef1f6; border-bottom: 2px solid #6c8cff; }
QPushButton#amberBtn {
    background: #ffb020; color: #1a1305; border: none; border-radius: 9px;
    padding: 4px 10px; font-size: 11px; font-weight: 600;
}
QPushButton#amberBtn:hover { background: #ffc04a; }
QPushButton#miniBtn {
    background: #1c2333; color: #b9c6ff; border: 1px solid #2f3a55; border-radius: 8px;
    padding: 3px 7px; font-size: 10px;
}
QPushButton#miniBtn:hover { border-color: #6c8cff; color: #e3e9ff; }
QPushButton#miniBtn:disabled { background: transparent; color: #4d5568; border-color: #232833; padding: 3px 7px; }
QPushButton#splitMain {
    background: #1c2333; color: #b9c6ff; border: 1px solid #2f3a55; border-right: none;
    border-top-left-radius: 8px; border-bottom-left-radius: 8px;
    padding: 3px 5px; font-size: 11px; font-family: 'Segoe UI';
}
QPushButton#splitMain:hover { border-color: #6c8cff; color: #e3e9ff; }
QPushButton#splitMain:disabled { background: transparent; color: #4d5568; border-color: #232833; }
QPushButton#splitArrow {
    background: #1c2333; color: #8b93a3; border: 1px solid #2f3a55;
    border-top-right-radius: 8px; border-bottom-right-radius: 8px;
    padding: 3px 4px; font-size: 8px; font-family: 'Segoe UI';
}
QPushButton#splitArrow:hover { border-color: #6c8cff; color: #e3e9ff; }
QPushButton#splitArrow:disabled { background: transparent; color: #4d5568; border-color: #232833; }
QPushButton#accordion {
    background: transparent; color: #c3cad8; border: none; text-align: left;
    padding: 6px 2px; font-size: 11px; font-weight: 600; font-family: 'Segoe UI';
}
QPushButton#accordion:hover { color: #eef1f6; }
QPushButton#ruleRemove {
    background: transparent; color: #6f7787; border: none; font-size: 15px;
    padding: 0; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px;
}
QPushButton#ruleRemove:hover { color: #ff8a8d; }
QLabel#toast {
    background: #232a3d; color: #e6e9f0; border: 1px solid #3b4250; border-radius: 10px;
    padding: 6px 12px; font-size: 11px; font-family: 'Segoe UI';
}
QMenu {
    background: #16181d; color: #e6e9f0; border: 1px solid #2a2f3a; padding: 4px;
    font-family: 'Segoe UI'; font-size: 11px;
}
QMenu::item { padding: 6px 16px; border-radius: 6px; }
QMenu::item:selected { background: #232a3d; }
QMenu::item:disabled { color: #4d5568; }
QMenu::separator { height: 1px; background: #2a2f3a; margin: 4px 6px; }
QFrame#prebreakBanner { background: #2a2113; border: 1px solid #5c4517; border-radius: 10px; }
QLabel#bannerLabel { color: #ffc45c; font-size: 11px; }
QFrame#updateBanner { background: #141b2e; border: 1px solid #2f3a55; border-radius: 10px; }
QLabel#updateLabel { color: #cdd8ff; font-size: 11px; }
QPushButton#updateBtn {
    background: #6c8cff; color: #0b0e14; border: none; border-radius: 8px;
    padding: 4px 10px; font-size: 11px; font-weight: 600; font-family: 'Segoe UI';
}
QPushButton#updateBtn:hover { background: #7f9bff; }
QPushButton#updateClose {
    background: transparent; color: #8b93a3; border: none; font-size: 12px; padding: 2px 4px;
}
QPushButton#updateClose:hover { color: #eef1f6; }
QFrame#listRow { background: #101217; border: 1px solid #232833; border-radius: 9px; }
QLabel#listTitle { color: #dfe4ee; font-size: 11px; }
QLabel#listSub { color: #6f7787; font-size: 10px; }
QLabel#ruleText { color: #dfe4ee; font-size: 11px; }
QFrame#statCard { background: #101217; border: 1px solid #232833; border-radius: 12px; }
QLabel#statValue { color: #eef1f6; font-size: 18px; font-weight: 600; }
QLabel#statCaption { color: #7d8698; font-size: 10px; }
QPushButton#statHead {
    background: transparent; color: #b6bece; border: none; text-align: left;
    padding: 2px 0; font-family: 'Segoe UI'; font-size: 11px; font-weight: 600;
}
QPushButton#statHead:hover { color: #eef1f6; }
QProgressBar#goalProgress { background: #222733; border: none; border-radius: 3px; }
QProgressBar#goalProgress::chunk { background: #6c8cff; border-radius: 3px; }
QComboBox {
    background: #101217; color: #e6e9f0; border: 1px solid #2b303c; border-radius: 8px;
    padding: 3px 8px; font-family: 'Segoe UI'; font-size: 11px;
}
QComboBox:hover { border-color: #3b4250; }
QComboBox:focus { border-color: #6c8cff; }
QComboBox::drop-down { border: none; width: 16px; }
QComboBox QAbstractItemView {
    background: #16181d; color: #e6e9f0; border: 1px solid #2a2f3a;
    selection-background-color: #232a3d; font-family: 'Segoe UI'; font-size: 11px;
}
QLineEdit {
    background: #101217; color: #e6e9f0; border: 1px solid #2b303c; border-radius: 8px;
    padding: 6px 8px; font-family: 'Segoe UI'; font-size: 12px;
    selection-background-color: #6c8cff; selection-color: #0b0e14;
}
QLineEdit:focus { border-color: #6c8cff; }
QSpinBox {
    background: #101217; color: #e6e9f0; border: 1px solid #2b303c; border-radius: 8px;
    padding: 4px 6px; font-family: 'Segoe UI'; font-size: 12px;
    selection-background-color: #6c8cff; selection-color: #0b0e14;
}
QSpinBox:focus { border-color: #6c8cff; }
QSpinBox::up-button, QSpinBox::down-button { width: 16px; border: none; background: transparent; }
QSpinBox::up-arrow { image: none; border-left: 4px solid transparent; border-right: 4px solid transparent; border-bottom: 5px solid #8b93a3; width: 0; height: 0; }
QSpinBox::down-arrow { image: none; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid #8b93a3; width: 0; height: 0; }
QSlider::groove:horizontal { height: 3px; background: #222733; border-radius: 1px; }
QSlider::sub-page:horizontal { background: #6c8cff; border-radius: 1px; }
QSlider::handle:horizontal { background: #dfe5ff; width: 10px; height: 10px; margin: -4px 0; border-radius: 5px; }
QSlider::handle:horizontal:hover { background: #ffffff; }
QLabel#groupLabel { color: #7d8698; font-size: 11px; }
QLabel#phaseLabel { color: #7d8698; font-size: 11px; font-weight: 600; }
QLabel#alertLabel { color: #ff8a8d; font-size: 11px; }
QLabel#hintLabel { color: #6f7787; font-size: 11px; }
QLabel#valueLabel { color: #c3cad8; font-size: 11px; }
"""

DIALOG_STYLE = """
QDialog#profileDialog { background: transparent; }
QFrame#dialogCard {
    background: #16181d; border: 1px solid #2a2f3a; border-radius: 14px;
}
QLabel#dialogTitle { color: #eef1f6; font-size: 13px; font-weight: 600; }
QPushButton#dialogOk {
    background: #6c8cff; color: #0b0e14; border: none; border-radius: 10px;
    padding: 6px 14px; font-size: 12px; font-weight: 600; font-family: 'Segoe UI';
}
QPushButton#dialogOk:hover { background: #7f9bff; }
QPushButton#dialogCancel {
    background: transparent; color: #c3cad8; border: 1px solid #2b303c;
    border-radius: 10px; padding: 6px 14px; font-size: 12px; font-family: 'Segoe UI';
}
QPushButton#dialogCancel:hover { border-color: #3b4250; color: #eef1f6; }
"""

def _progress_style(color):
    return (
        f"QProgressBar#progress {{ background: {theme.c('groove')}; border: none; border-radius: 2px; }}"
        f"QProgressBar#progress::chunk {{ background: {color}; border-radius: 2px; }}"
    )


class StateAvatar(QWidget):
    """Avatar vectorial pequeño que cambia de color y expresión según el estado."""

    COLORS = {
        "alert": "#ff5a5f",
        "prebreak": "#ffb020",
        "break": "#ff8a5c",
        "paused": "#8b93a3",
        "idle": "#4d5568",
    }

    def _state_color(self, state):
        if state == "focus":
            return theme.c("accent")
        if theme.current_background() == "pastel" and state == "idle":
            return theme.c("text_disabled")
        return self.COLORS.get(state, theme.c("accent"))

    def __init__(self, size=22, parent=None):
        super().__init__(parent)
        self._size = size
        self._state = "idle"
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    @property
    def state(self):
        return self._state

    def set_state(self, state):
        if state != "focus" and state not in self.COLORS:
            state = "idle"
        if state != self._state:
            self._state = state
            self.update()

    def paintEvent(self, event):
        s = float(self._size)
        color = QColor(self._state_color(self._state))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        halo = QColor(color)
        halo.setAlpha(55)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QRectF(0, 0, s, s))
        painter.setBrush(color)
        painter.drawEllipse(QRectF(s * 0.12, s * 0.12, s * 0.76, s * 0.76))
        ink = QColor("#0b0e14")
        stroke = max(1.1, s * 0.065)
        ey = s * 0.42
        if self._state == "break":
            # Ojos cerrados y sonrisa: descanso.
            pen = QPen(ink, stroke, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawArc(QRectF(s * 0.28, ey - s * 0.04, s * 0.16, s * 0.12), 200 * 16, 140 * 16)
            painter.drawArc(QRectF(s * 0.56, ey - s * 0.04, s * 0.16, s * 0.12), 200 * 16, 140 * 16)
            painter.drawArc(QRectF(s * 0.32, s * 0.48, s * 0.36, s * 0.24), 200 * 16, 140 * 16)
            painter.end()
            return
        # Ojos
        painter.setPen(Qt.NoPen)
        painter.setBrush(ink)
        if self._state == "alert":
            r = s * 0.085
            painter.drawEllipse(QRectF(s * 0.32 - r, ey - r, 2 * r, 2 * r))
            painter.drawEllipse(QRectF(s * 0.68 - r, ey - r, 2 * r, 2 * r))
        else:
            r = s * 0.06
            painter.drawEllipse(QRectF(s * 0.34 - r, ey - r, 2 * r, 2 * r))
            painter.drawEllipse(QRectF(s * 0.66 - r, ey - r, 2 * r, 2 * r))
        # Boca
        pen = QPen(ink, stroke, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        if self._state == "alert":
            painter.setBrush(ink)
            painter.drawEllipse(QRectF(s * 0.40, s * 0.58, s * 0.20, s * 0.18))
        elif self._state == "prebreak":
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(s * 0.38, s * 0.68), QPointF(s * 0.62, s * 0.68))
            painter.drawLine(QPointF(s * 0.28, s * 0.30), QPointF(s * 0.42, s * 0.34))
            painter.drawLine(QPointF(s * 0.72, s * 0.30), QPointF(s * 0.58, s * 0.34))
        elif self._state == "focus":
            painter.setBrush(Qt.NoBrush)
            painter.drawArc(QRectF(s * 0.36, s * 0.52, s * 0.28, s * 0.22), 200 * 16, 140 * 16)
        else:
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(s * 0.42, s * 0.66), QPointF(s * 0.58, s * 0.66))
        painter.end()


class SplitAddButton(QWidget):
    """Botón compacto + con flecha desplegable (ej. agregar dominio o ruta)."""

    def __init__(self, default_callback, menu, tooltip="", parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        self.main_btn = QPushButton("+")
        self.main_btn.setObjectName("splitMain")
        self.main_btn.setCursor(Qt.PointingHandCursor)
        self.main_btn.setFocusPolicy(Qt.NoFocus)
        self.main_btn.setToolTip(tooltip)
        if default_callback is not None:
            self.main_btn.clicked.connect(default_callback)
        else:
            self.main_btn.setEnabled(False)
        self.arrow_btn = QPushButton("\u25be")
        self.arrow_btn.setObjectName("splitArrow")
        self.arrow_btn.setCursor(Qt.PointingHandCursor)
        self.arrow_btn.setFocusPolicy(Qt.NoFocus)
        self.arrow_btn.setToolTip(tr("Más opciones"))
        self._menu = menu
        self.arrow_btn.clicked.connect(self._show_menu)
        lay.addWidget(self.main_btn)
        lay.addWidget(self.arrow_btn)

    def _show_menu(self):
        self._menu.exec(self.arrow_btn.mapToGlobal(QPoint(0, self.arrow_btn.height())))

    def mark_added(self):
        self.main_btn.setText("\u2713")
        self.main_btn.setEnabled(False)
        self.arrow_btn.setEnabled(False)


class ProfileNameDialog(QDialog):
    """Diálogo oscuro para crear o renombrar perfiles, con el estilo del widget."""

    def __init__(self, parent, title, label, text=""):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle(title)
        self.setStyleSheet(theme.apply(STYLE + DIALOG_STYLE))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("dialogCard")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(6)
        title_label = QLabel(title)
        title_label.setObjectName("dialogTitle")
        header.addWidget(title_label)
        header.addStretch(1)
        close_btn = QPushButton("\u2715")
        close_btn.setObjectName("icon")
        close_btn.setToolTip(tr("Cerrar"))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFocusPolicy(Qt.NoFocus)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn)
        lay.addLayout(header)
        caption = QLabel(label)
        caption.setObjectName("hintLabel")
        caption.setWordWrap(True)
        lay.addWidget(caption)
        self.edit = QLineEdit(text)
        self.edit.setMaxLength(40)
        enable_clear_button(self.edit)
        self.edit.returnPressed.connect(self.accept)
        lay.addWidget(self.edit)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel_btn = QPushButton(tr("Cancelar"))
        cancel_btn.setObjectName("dialogCancel")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFocusPolicy(Qt.NoFocus)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        ok_btn = QPushButton(tr("Aceptar"))
        ok_btn.setObjectName("dialogOk")
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        buttons.addWidget(ok_btn)
        lay.addLayout(buttons)
        self.setFixedWidth(300)
        self.adjustSize()
        self.edit.setFocus()
        self.edit.selectAll()

    def value(self):
        return self.edit.text().strip()


class FocusWidget(QWidget):
    startClicked = Signal()
    resetClicked = Signal()
    postponeClicked = Signal()
    hideRequested = Signal()
    focusMinutesChanged = Signal(int)
    breakMinutesChanged = Signal(int)
    longBreakMinutesChanged = Signal(int)
    longBreakEveryChanged = Signal(int)
    prebreakSecondsChanged = Signal(int)
    graceSecondsChanged = Signal(int)
    guardModeChanged = Signal(str)
    goalChanged = Signal(str)
    profileChanged = Signal(str)
    saveProfileRequested = Signal(str)
    profileCreateRequested = Signal(str)
    profileRenameRequested = Signal(str, str)
    profileDeleteRequested = Signal(str)
    commitmentChanged = Signal(bool)
    hotkeyChanged = Signal(str, str)
    tabActionChanged = Signal(str)
    appActionChanged = Signal(str)
    blocklistChanged = Signal(list)
    appsChanged = Signal(list)
    whitelistChanged = Signal(list)
    volumeChanged = Signal(int)
    mutedToggled = Signal(bool)
    pillOpacityChanged = Signal(int)
    updateDownloadRequested = Signal()
    updateDismissed = Signal(str)
    accentChanged = Signal(str)
    backgroundChanged = Signal(str)
    languageChanged = Signal(str)
    dailyGoalChanged = Signal(int)
    holdCompleted = Signal(str)

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        language = str(cfg.get("language", "es") or "es")
        self._language = language if language in ("es", "en") else "es"
        set_language(self._language)
        try:
            self._daily_goal = max(15, min(720, int(cfg.get("daily_goal_minutes", 120) or 120)))
        except (TypeError, ValueError):
            self._daily_goal = 120
        accent = str(cfg.get("accent", theme.DEFAULT_ACCENT) or theme.DEFAULT_ACCENT)
        self._accent = accent if accent in theme.ACCENTS else theme.DEFAULT_ACCENT
        background = str(cfg.get("background", theme.DEFAULT_BACKGROUND) or theme.DEFAULT_BACKGROUND)
        self._background = background if background in theme.BACKGROUNDS else theme.DEFAULT_BACKGROUND
        theme.set_accent(self._accent)
        theme.set_background(self._background)
        self._focus = int(cfg["focus_minutes"])
        self._break = int(cfg["break_minutes"])
        self._guard_mode = cfg.get("guard_mode", "blacklist")
        if self._guard_mode not in ("blacklist", "whitelist"):
            self._guard_mode = "blacklist"
        self._tab_action = cfg.get("tab_action", "switch")
        self._app_action = cfg.get("app_action", "minimize")
        self._goal = str(cfg.get("goal", "") or "")
        self._profiles = dict(cfg.get("profiles", {}) or {})
        self._active_profile = str(cfg.get("active_profile", "Personalizado") or "Personalizado")
        self._commitment = bool(cfg.get("commitment_mode", True))
        self._hotkey_start = clean_hotkey(cfg.get("hotkey_start"), "Ctrl+Alt+S")
        self._hotkey_pill = clean_hotkey(cfg.get("hotkey_pill"), "Ctrl+Alt+P")
        self._hold_kind = ""
        self._hold_done = ""
        self._hold_clock = QElapsedTimer()
        self._hold_timer = QTimer(self)
        self._hold_timer.setInterval(30)
        self._hold_timer.timeout.connect(self._hold_tick)
        self._alert = False
        self._prebreak = False
        self._update_version = ""
        self._phase = "focus"
        self._running = False
        self._can_resume = False
        self._compact = False
        self._restore_compact = False
        self._pill_opacity = max(PILL_OPACITY_MIN, min(1.0, float(cfg.get("pill_opacity", 0.9))))
        self._dragging = False
        self._drag_candidate = False
        self._press_global = QPoint()
        self._drag_offset = None
        self._anim_group = None
        self._focus_chips = {}
        self._break_chips = {}
        self._mode_chips = {}
        self._tab_action_chips = {}
        self._app_action_chips = {}
        self._open_windows = []
        self._browser_tabs = []
        self._scan_done = False
        self._scanner = None
        self._blocked_sites = clean_sites(cfg.get("blocked_sites", []))
        self._blocked_apps = clean_apps(cfg.get("blocked_apps", []))
        self._whitelist = clean_whitelist(cfg.get("whitelist", []))
        self._rules_open = False
        self._favicons = FaviconManager(self)
        self._favicons.loaded.connect(self._on_favicon_loaded)

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("Focus")
        self.setStyleSheet(theme.apply(STYLE))
        self.setFixedWidth(WIDGET_WIDTH)

        self._toast = QLabel(self)
        self._toast.setObjectName("toast")
        self._toast.setAlignment(Qt.AlignCenter)
        self._toast.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast.hide)

        # Al acercar el mouse a la píldora se abre; al alejarlo se vuelve a cerrar.
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(350)
        self._hover_timer.timeout.connect(self._on_hover_leave_timeout)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.setSizeConstraint(QLayout.SetNoConstraint)

        # ------------------------------------------------------------ expandida
        self.expanded_content = QWidget(self)
        ex = QVBoxLayout(self.expanded_content)
        ex.setContentsMargins(22, 14, 22, 18)
        ex.setSpacing(0)

        header = QHBoxLayout()
        header.setSpacing(2)
        self.avatar = StateAvatar(20)
        header.addWidget(self.avatar, 0, Qt.AlignVCenter)
        header.addSpacing(5)
        title = QLabel("Focus")
        title.setToolTip(f"Focus v{APP_VERSION}")
        title_font = QFont("Segoe UI")
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.DemiBold)
        title.setFont(title_font)
        header.addWidget(title)
        header.addSpacing(4)
        self.profile_combo = QComboBox()
        self.profile_combo.setFocusPolicy(Qt.NoFocus)
        self.profile_combo.setCursor(Qt.PointingHandCursor)
        self.profile_combo.setFixedHeight(24)
        self.profile_combo.setMinimumWidth(82)
        self.profile_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.profile_combo.setToolTip(tr("Perfil de sesión (se guarda automáticamente)"))
        try:
            self.profile_combo.view().setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        except Exception:
            pass
        self.profile_combo.currentTextChanged.connect(self._on_profile_selected)
        header.addWidget(self.profile_combo, 1, Qt.AlignVCenter)
        self.profile_menu_btn = QPushButton("\u2022\u2022\u2022")
        self.profile_menu_btn.setObjectName("icon")
        self.profile_menu_btn.setToolTip(tr("Opciones de perfil"))
        self.profile_menu_btn.setCursor(Qt.PointingHandCursor)
        self.profile_menu_btn.setFocusPolicy(Qt.NoFocus)
        self.profile_menu_btn.clicked.connect(self._show_profile_menu)
        header.addWidget(self.profile_menu_btn)
        self.mute_btn = QPushButton("")
        self.mute_btn.setObjectName("icon")
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.setFocusPolicy(Qt.NoFocus)
        self.mute_btn.clicked.connect(self._on_mute_clicked)
        header.addWidget(self.mute_btn)
        self.view_btn = QPushButton("\u25c9")
        self.view_btn.setObjectName("icon")
        self.view_btn.setToolTip(tr("Vista compacta (píldora)"))
        self.view_btn.setCursor(Qt.PointingHandCursor)
        self.view_btn.setFocusPolicy(Qt.NoFocus)
        self.view_btn.clicked.connect(lambda: self.set_compact(True, smooth=True))
        header.addWidget(self.view_btn)
        close_btn = QPushButton("\u2715")
        close_btn.setObjectName("icon")
        close_btn.setToolTip(tr("Salir de la aplicación"))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFocusPolicy(Qt.NoFocus)
        close_btn.clicked.connect(self.hideRequested.emit)
        header.addWidget(close_btn)
        ex.addLayout(header)
        ex.addSpacing(5)

        self.goal_edit = QLineEdit(self._goal)
        self.goal_edit.setPlaceholderText(tr("Objetivo: ej. Terminar guía de estudio"))
        self.goal_edit.setMaxLength(120)
        enable_clear_button(self.goal_edit)
        self.goal_edit.setToolTip(tr("Objetivo actual del bloque de enfoque"))
        self.goal_edit.editingFinished.connect(self._on_goal_edited)
        ex.addWidget(self.goal_edit)
        ex.addSpacing(4)

        self.update_banner = QFrame()
        self.update_banner.setObjectName("updateBanner")
        ub = QHBoxLayout(self.update_banner)
        ub.setContentsMargins(10, 4, 4, 6)
        ub.setSpacing(6)
        self.update_label = QLabel(tr("Nueva versión disponible"))
        self.update_label.setObjectName("updateLabel")
        ub.addWidget(self.update_label, 1)
        self.update_btn = QPushButton(tr("Descargar"))
        self.update_btn.setObjectName("updateBtn")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setFocusPolicy(Qt.NoFocus)
        self.update_btn.setToolTip(tr("Abrir la página de descarga de la nueva versión"))
        self.update_btn.clicked.connect(self.updateDownloadRequested.emit)
        ub.addWidget(self.update_btn)
        self.update_close_btn = QPushButton("\u2715")
        self.update_close_btn.setObjectName("updateClose")
        self.update_close_btn.setCursor(Qt.PointingHandCursor)
        self.update_close_btn.setFocusPolicy(Qt.NoFocus)
        self.update_close_btn.setToolTip(tr("No avisar de esta versión"))
        self.update_close_btn.clicked.connect(self._on_update_close)
        ub.addWidget(self.update_close_btn)
        self.update_banner.hide()
        ex.addWidget(self.update_banner)

        self._refresh_profile_combo()

        # Pestañas
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(12)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tabs = []
        tab_names = (tr("Enfoque"), tr("Guard"), tr("Tiempos"), tr("Stats"), tr("Ajustes"))
        for index, name in enumerate(tab_names):
            tab = QPushButton(name)
            tab.setObjectName("tab")
            tab.setCheckable(True)
            tab.setCursor(Qt.PointingHandCursor)
            tab.setFocusPolicy(Qt.NoFocus)
            tab.clicked.connect(lambda _checked=False, i=index: self._set_page(i))  # bloqueado si se arrastra
            self._tab_group.addButton(tab)
            self._tabs.append(tab)
            tabs_row.addWidget(tab)
        tabs_row.addStretch(1)
        ex.addLayout(tabs_row)
        ex.addSpacing(2)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_timer_page())
        self.stack.addWidget(self._build_guard_page())
        self.stack.addWidget(self._build_times_page())
        self.stack.addWidget(self._build_stats_page())
        self.stack.addWidget(self._build_settings_page())
        ex.addWidget(self.stack)
        root.addWidget(self.expanded_content)

        # ------------------------------------------------------------ píldora
        self.pill_content = QWidget(self)
        pl = QHBoxLayout(self.pill_content)
        pl.setContentsMargins(12, 0, 12, 0)
        pl.setSpacing(7)
        self.pill_avatar = StateAvatar(16)
        self.pill_time_label = QLabel(format_time(self._focus * 60))
        pill_font = QFont("Segoe UI")
        pill_font.setPixelSize(15)
        pill_font.setWeight(QFont.DemiBold)
        self.pill_time_label.setFont(pill_font)
        self.pill_goal_label = QLabel("")
        pill_goal_font = QFont("Segoe UI")
        pill_goal_font.setPixelSize(10)
        self.pill_goal_label.setFont(pill_goal_font)
        self.pill_goal_label.setStyleSheet(f"color: {theme.c('pill_text')};")
        pl.addWidget(self.pill_avatar, 0, Qt.AlignVCenter)
        pl.addWidget(self.pill_time_label, 0, Qt.AlignVCenter)
        pl.addWidget(self.pill_goal_label, 1, Qt.AlignVCenter)
        pl.addStretch(0)
        self.pill_content.hide()
        root.addWidget(self.pill_content)

        self._tabs[0].setChecked(True)
        self.set_muted(bool(cfg.get("muted", False)), emit=False)
        self._set_page(0, fit=False)
        self._update_colors()
        self._update_goal_display()
        self._update_pill_tooltip()
        self._apply_view(False, smooth=False)
        self._fit_height()

    # ------------------------------------------------------------------ construcción de páginas
    def _build_timer_page(self):
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(0)

        self.phase_label = QLabel(tr("ENFOQUE"))
        self.phase_label.setObjectName("phaseLabel")
        self.phase_label.setAlignment(Qt.AlignCenter)
        phase_font = QFont("Segoe UI")
        phase_font.setPixelSize(11)
        phase_font.setWeight(QFont.DemiBold)
        phase_font.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        self.phase_label.setFont(phase_font)
        lay.addWidget(self.phase_label)

        self.time_label = QLabel(format_time(self._focus * 60))
        self.time_label.setAlignment(Qt.AlignCenter)
        time_font = QFont("Segoe UI")
        time_font.setPixelSize(52)
        time_font.setWeight(QFont.DemiBold)
        self.time_label.setFont(time_font)
        lay.addWidget(self.time_label)

        self.progress = QProgressBar()
        self.progress.setObjectName("progress")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setStyleSheet(_progress_style(theme.c("accent")))
        lay.addSpacing(4)
        lay.addWidget(self.progress)
        lay.addSpacing(12)

        for label_text, options, current, store, handler in (
            (tr("Enfoque"), FOCUS_OPTIONS, self._focus, self._focus_chips, self._on_focus_chip),
            (tr("Descanso"), BREAK_OPTIONS, self._break, self._break_chips, self._on_break_chip),
        ):
            row = QHBoxLayout()
            row.setSpacing(6)
            group_label = QLabel(label_text)
            group_label.setObjectName("groupLabel")
            row.addWidget(group_label)
            row.addStretch(1)
            for minutes in sorted(set(options) | {current}):
                chip = QPushButton(f"{minutes}m")
                chip.setObjectName("chip")
                chip.setCheckable(True)
                chip.setChecked(minutes == current)
                chip.setCursor(Qt.PointingHandCursor)
                chip.setFocusPolicy(Qt.NoFocus)
                chip.clicked.connect(lambda _checked=False, m=minutes, h=handler: h(m))
                store[minutes] = chip
                row.addWidget(chip)
            lay.addLayout(row)
            lay.addSpacing(6)

        # Aviso previo al descanso (ámbar) con botón +5 min
        self.prebreak_banner = QFrame()
        self.prebreak_banner.setObjectName("prebreakBanner")
        banner = QHBoxLayout(self.prebreak_banner)
        banner.setContentsMargins(12, 5, 6, 5)
        banner.setSpacing(8)
        self.prebreak_label = QLabel(tr("Descanso en {time}", time="00:20"))
        self.prebreak_label.setObjectName("bannerLabel")
        banner.addWidget(self.prebreak_label)
        banner.addStretch(1)
        self.postpone_btn = QPushButton("+5 min")
        self.postpone_btn.setObjectName("amberBtn")
        self.postpone_btn.setCursor(Qt.PointingHandCursor)
        self.postpone_btn.setFocusPolicy(Qt.NoFocus)
        self.postpone_btn.setToolTip(tr("Posponer el descanso 5 minutos"))
        self.postpone_btn.clicked.connect(self.postponeClicked.emit)
        banner.addWidget(self.postpone_btn)
        self.prebreak_banner.hide()
        lay.addWidget(self.prebreak_banner)
        lay.addSpacing(8)

        self.alert_label = QLabel("")
        self.alert_label.setObjectName("alertLabel")
        self.alert_label.setAlignment(Qt.AlignCenter)
        self.alert_label.setFixedHeight(16)
        lay.addWidget(self.alert_label)
        lay.addSpacing(4)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.primary_btn = QPushButton(tr("Iniciar"))
        self.primary_btn.setObjectName("primary")
        self.primary_btn.setCursor(Qt.PointingHandCursor)
        self.primary_btn.setFocusPolicy(Qt.NoFocus)
        self.primary_btn.pressed.connect(lambda: self._hold_press("primary"))
        self.primary_btn.released.connect(lambda: self._hold_release("primary"))
        self.primary_btn.clicked.connect(self._on_primary_clicked)
        controls.addWidget(self.primary_btn, 1)
        self.reset_btn = QPushButton(tr("Reiniciar"))
        self.reset_btn.setObjectName("ghost")
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.setFocusPolicy(Qt.NoFocus)
        self.reset_btn.pressed.connect(lambda: self._hold_press("reset"))
        self.reset_btn.released.connect(lambda: self._hold_release("reset"))
        self.reset_btn.clicked.connect(self._on_reset_clicked)
        controls.addWidget(self.reset_btn)
        lay.addLayout(controls)
        self.hold_bar = QProgressBar()
        self.hold_bar.setObjectName("holdBar")
        self.hold_bar.setRange(0, 100)
        self.hold_bar.setValue(0)
        self.hold_bar.setTextVisible(False)
        self.hold_bar.setFixedHeight(3)
        self.hold_bar.hide()
        lay.addWidget(self.hold_bar)
        return page

    def _build_guard_page(self):
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(GUARD_PAGE_HEIGHT)
        scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        content = QWidget()
        content.setObjectName("page")
        content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 12, 4, 4)
        lay.setSpacing(0)

        hint = QLabel(tr("Modo de operación"))
        hint.setObjectName("hintLabel")
        lay.addWidget(hint)
        lay.addSpacing(4)
        self._make_choice_chips(
            lay,
            (("blacklist", tr("Lista Negra (Normal)")), ("whitelist", tr("Lista Blanca (Estricta)"))),
            self._guard_mode,
            self._mode_chips,
            self._on_guard_mode_clicked,
        )
        for chip in self._mode_chips.values():
            chip.setToolTip(
                tr("Bloquea solo lo que añadas a las listas")
                if chip is self._mode_chips.get("blacklist")
                else tr("Bloquea todo salvo lo añadido a Permitidos")
            )
        lay.addSpacing(9)

        comp_row = QHBoxLayout()
        comp_row.setSpacing(6)
        self.commitment_chip = QPushButton(tr("Modo Compromiso"))
        self.commitment_chip.setObjectName("chip")
        self.commitment_chip.setCheckable(True)
        self.commitment_chip.setChecked(self._commitment)
        self.commitment_chip.setCursor(Qt.PointingHandCursor)
        self.commitment_chip.setFocusPolicy(Qt.NoFocus)
        self.commitment_chip.setToolTip(
            tr("Durante el enfoque: mantén presionado 2 s para pausar o reiniciar, bloquea ventanas privadas y no permite salir de la app")
        )
        self.commitment_chip.clicked.connect(self._on_commitment_clicked)
        comp_row.addWidget(self.commitment_chip)
        comp_row.addStretch(1)
        lay.addLayout(comp_row)
        lay.addSpacing(9)

        hint = QLabel(tr("Acción en pestañas bloqueadas"))
        hint.setObjectName("hintLabel")
        lay.addWidget(hint)
        lay.addSpacing(4)
        self._make_choice_chips(
            lay,
            (("close", tr("Cerrar pestaña")), ("switch", tr("Cambiar pestaña")), ("warn", tr("Solo advertir"))),
            self._tab_action,
            self._tab_action_chips,
            self._on_tab_action_clicked,
        )
        lay.addSpacing(9)

        hint = QLabel(tr("Acción en programas bloqueados"))
        hint.setObjectName("hintLabel")
        lay.addWidget(hint)
        lay.addSpacing(4)
        self._make_choice_chips(
            lay,
            (("minimize", tr("Minimizar")), ("close", tr("Cerrar app"))),
            self._app_action,
            self._app_action_chips,
            self._on_app_action_clicked,
        )
        lay.addSpacing(10)

        # ---------------------------------------------- Reglas activas (acordeón)
        rules_header = QHBoxLayout()
        rules_header.setSpacing(4)
        self.rules_toggle_btn = QPushButton(tr("Reglas activas ({count}) {arrow}", count=0, arrow="\u25b8"))
        self.rules_toggle_btn.setObjectName("accordion")
        self.rules_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.rules_toggle_btn.setFocusPolicy(Qt.NoFocus)
        self.rules_toggle_btn.setToolTip(tr("Mostrar u ocultar las reglas activas"))
        self.rules_toggle_btn.clicked.connect(self._toggle_rules)
        rules_header.addWidget(self.rules_toggle_btn, 1)
        self.presets_menu = QMenu(self)
        for label, _rules in BLOCK_PRESETS:
            action = self.presets_menu.addAction(tr(label))
            action.triggered.connect(lambda _checked=False, name=label: self._apply_preset(name))
        self.presets_btn = QPushButton(tr("Presets") + " \u25be")
        self.presets_btn.setObjectName("chip")
        self.presets_btn.setCursor(Qt.PointingHandCursor)
        self.presets_btn.setFocusPolicy(Qt.NoFocus)
        self.presets_btn.setToolTip(tr("Añadir reglas rápidas a la Lista Negra"))
        self.presets_btn.setMenu(self.presets_menu)
        rules_header.addWidget(self.presets_btn, 0, Qt.AlignRight)
        lay.addLayout(rules_header)
        lay.addSpacing(2)

        self.rules_body = QWidget()
        self.rules_body.setObjectName("page")
        rb = QVBoxLayout(self.rules_body)
        rb.setContentsMargins(0, 4, 0, 2)
        rb.setSpacing(5)
        input_row = QHBoxLayout()
        input_row.setSpacing(5)
        self.rule_input = QLineEdit()
        self.rule_input.setPlaceholderText(tr("Sitio, ruta o programa.exe"))
        enable_clear_button(self.rule_input)
        self.rule_input.returnPressed.connect(self._on_manual_add)
        input_row.addWidget(self.rule_input, 1)
        self.rule_add_btn = QPushButton("+")
        self.rule_add_btn.setObjectName("miniBtn")
        self.rule_add_btn.setFixedSize(28, 26)
        self.rule_add_btn.setCursor(Qt.PointingHandCursor)
        self.rule_add_btn.setFocusPolicy(Qt.NoFocus)
        self.rule_add_btn.setToolTip(tr("Añadir regla"))
        self.rule_add_btn.clicked.connect(self._on_manual_add)
        input_row.addWidget(self.rule_add_btn)
        rb.addLayout(input_row)
        self.rules_list_layout = QVBoxLayout()
        self.rules_list_layout.setContentsMargins(0, 0, 0, 0)
        self.rules_list_layout.setSpacing(4)
        rb.addLayout(self.rules_list_layout)
        self.rules_body.hide()
        lay.addWidget(self.rules_body)
        lay.addSpacing(8)

        self._list_sections = {}
        lay.addSpacing(2)
        self.refresh_windows_btn, self.windows_layout = self._add_list_section(
            lay, "windows", tr("Programas abiertos"), tr("Pulsa Actualizar para escanear.")
        )
        lay.addSpacing(4)
        self.refresh_tabs_btn, self.tabs_layout = self._add_list_section(
            lay, "tabs", tr("Pestañas del navegador"), tr("Pulsa Actualizar para escanear.")
        )
        lay.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)
        self._update_rules_ui()
        self._render_open_windows()
        self._render_browser_tabs()
        return page

    def _make_choice_chips(self, parent_layout, choices, current, store, handler):
        row = QHBoxLayout()
        row.setSpacing(6)
        for key, label in choices:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setChecked(key == current)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFocusPolicy(Qt.NoFocus)
            chip.clicked.connect(lambda _checked=False, k=key, h=handler: h(k))
            store[key] = chip
            row.addWidget(chip)
        row.addStretch(1)
        parent_layout.addLayout(row)

    def _add_list_section(self, parent_layout, key, title_text, placeholder):
        header = QHBoxLayout()
        header.setSpacing(4)
        toggle = QPushButton(f"{title_text} (0) \u25b8")
        toggle.setObjectName("accordion")
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setFocusPolicy(Qt.NoFocus)
        toggle.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        toggle.setToolTip(tr("Mostrar u ocultar esta lista"))
        toggle.clicked.connect(lambda _checked=False, k=key: self._toggle_list_section(k))
        header.addWidget(toggle, 1)
        button = QPushButton(tr("Actualizar"))
        button.setObjectName("chip")
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        button.clicked.connect(lambda _checked=False, k=key: self._open_section_and_refresh(k))
        header.addWidget(button, 0, Qt.AlignRight)
        parent_layout.addLayout(header)
        parent_layout.addSpacing(2)
        container = QWidget()
        container.setObjectName("page")
        container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        box = QVBoxLayout(container)
        box.setContentsMargins(0, 4, 0, 2)
        box.setSpacing(4)
        box.addWidget(self._placeholder(placeholder))
        container.hide()
        parent_layout.addWidget(container)
        self._list_sections[key] = {
            "title": title_text,
            "toggle": toggle,
            "body": container,
            "open": False,
        }
        return button, box

    def _toggle_list_section(self, key):
        entry = getattr(self, "_list_sections", {}).get(key)
        if entry is None:
            return
        entry["open"] = not entry["open"]
        entry["body"].setVisible(entry["open"])
        self._update_list_section_ui(key)

    def _open_section_and_refresh(self, key):
        entry = getattr(self, "_list_sections", {}).get(key)
        if entry is not None:
            entry["open"] = True
            entry["body"].show()
            self._update_list_section_ui(key)
        self._refresh_open()

    def _update_list_section_ui(self, key):
        entry = getattr(self, "_list_sections", {}).get(key)
        if entry is None:
            return
        count = len(self._open_windows) if key == "windows" else len(self._browser_tabs)
        arrow = "\u25be" if entry["open"] else "\u25b8"
        entry["toggle"].setText(f"{entry['title']} ({count}) {arrow}")

    def _placeholder(self, text):
        label = QLabel(text)
        label.setObjectName("hintLabel")
        label.setAlignment(Qt.AlignCenter)
        label.setContentsMargins(0, 8, 0, 8)
        return label

    def _build_times_page(self):
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(0)

        self.spin_focus = self._add_spin_row(
            lay, tr("Duración de enfoque"), "min", LIMITS["focus_minutes"], self._cfg["focus_minutes"]
        )
        self.spin_break = self._add_spin_row(
            lay, tr("Descanso corto"), "min", LIMITS["break_minutes"], self._cfg["break_minutes"]
        )
        self.spin_long = self._add_spin_row(
            lay, tr("Descanso largo"), "min", LIMITS["long_break_minutes"], self._cfg["long_break_minutes"]
        )
        self.spin_every = self._add_spin_row(
            lay, tr("Descanso largo cada"), tr("ciclos"), LIMITS["long_break_every"], self._cfg["long_break_every"]
        )
        self.spin_prebreak = self._add_spin_row(
            lay, tr("Aviso previo al bloqueo"), "s", LIMITS["prebreak_seconds"], self._cfg["prebreak_seconds"]
        )
        self.spin_grace = self._add_spin_row(
            lay, tr("Gracia de Focus Guard"), "s", LIMITS["grace_seconds"], self._cfg["grace_seconds"]
        )

        presets_row = QHBoxLayout()
        presets_row.setSpacing(6)
        preset_label = QLabel(tr("Presets"))
        preset_label.setObjectName("groupLabel")
        presets_row.addWidget(preset_label)
        presets_row.addStretch(1)
        for label, (_focus, _short, _long) in TIME_PRESETS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFocusPolicy(Qt.NoFocus)
            chip.setToolTip(tr("Enfoque {focus} min · Descanso corto {short} min · Descanso largo {long} min", focus=_focus, short=_short, long=_long))
            chip.clicked.connect(lambda _checked=False, vals=(_focus, _short, _long): self._apply_time_preset(*vals))
            presets_row.addWidget(chip)
        lay.addLayout(presets_row)
        lay.addSpacing(12)

        audio_label = QLabel(tr("Audio y píldora"))
        audio_label.setObjectName("groupLabel")
        lay.addWidget(audio_label)
        lay.addSpacing(7)

        volume_percent = int(round(max(0.0, min(1.0, float(self._cfg.get("volume", 0.7)))) * 100))
        self.volume_slider, self.volume_value = self._add_slider_row(lay, tr("Volumen"), 0, 100, volume_percent)
        self.volume_slider.valueChanged.connect(self._on_volume_slider)
        opacity_percent = int(round(self._pill_opacity * 100))
        self.opacity_slider, self.opacity_value = self._add_slider_row(
            lay, tr("Opacidad de la píldora"), int(round(PILL_OPACITY_MIN * 100)), 100, opacity_percent
        )
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider)
        self.volume_value.setText(f"{volume_percent}%")
        self.opacity_value.setText(f"{opacity_percent}%")

        self.spin_focus.valueChanged.connect(self._on_spin_focus)
        self.spin_break.valueChanged.connect(self._on_spin_break)
        self.spin_long.valueChanged.connect(self.longBreakMinutesChanged.emit)
        self.spin_every.valueChanged.connect(self.longBreakEveryChanged.emit)
        self.spin_prebreak.valueChanged.connect(self.prebreakSecondsChanged.emit)
        self.spin_grace.valueChanged.connect(self.graceSecondsChanged.emit)
        return page

    def _add_spin_row(self, parent_layout, label_text, suffix, limits, value):
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(label_text)
        label.setObjectName("groupLabel")
        row.addWidget(label)
        row.addStretch(1)
        spin = QSpinBox()
        spin.setRange(int(limits[0]), int(limits[1]))
        spin.setValue(int(value))
        spin.setSuffix(f" {suffix}")
        spin.setFixedWidth(88)
        spin.setAlignment(Qt.AlignRight)
        spin.setKeyboardTracking(False)
        row.addWidget(spin)
        parent_layout.addLayout(row)
        parent_layout.addSpacing(7)
        return spin

    def _add_slider_row(self, parent_layout, label_text, minimum, maximum, value):
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(label_text)
        label.setObjectName("groupLabel")
        row.addWidget(label)
        row.addStretch(1)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(max(minimum, min(maximum, value)))
        slider.setFixedWidth(130)
        slider.setFocusPolicy(Qt.NoFocus)
        slider.setCursor(Qt.PointingHandCursor)
        row.addWidget(slider)
        value_label = QLabel("")
        value_label.setObjectName("valueLabel")
        value_label.setFixedWidth(34)
        value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(value_label)
        parent_layout.addLayout(row)
        parent_layout.addSpacing(6)
        return slider, value_label

    def _make_stat_section(self, key, title):
        """Tarjeta de Stats con cabecera desplegable."""
        card = QFrame()
        card.setObjectName("statCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(10, 7, 10, 8)
        outer.setSpacing(3)
        toggle = QPushButton(tr(title) + " \u25b8")
        toggle.setObjectName("statHead")
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setFocusPolicy(Qt.NoFocus)
        toggle.setToolTip(tr("Mostrar u ocultar esta lista"))
        toggle.clicked.connect(lambda _checked=False, k=key: self._toggle_stat_section(k))
        outer.addWidget(toggle)
        body = QWidget()
        body.setObjectName("page")
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 3, 0, 2)
        body_lay.setSpacing(4)
        body.hide()
        outer.addWidget(body)
        self._stat_sections[key] = {"title": title, "toggle": toggle, "body": body, "open": False}
        return card, body_lay

    def _update_stat_section_ui(self, key, count=None):
        entry = getattr(self, "_stat_sections", {}).get(key)
        if entry is None:
            return
        arrow = "\u25be" if entry["open"] else "\u25b8"
        title = tr(entry["title"])
        if count is not None:
            title += f" ({int(count)})"
        entry["toggle"].setText(f"{title} {arrow}")

    def _toggle_stat_section(self, key):
        entry = getattr(self, "_stat_sections", {}).get(key)
        if entry is None:
            return
        entry["open"] = not entry["open"]
        entry["body"].setVisible(entry["open"])
        entry["body"].updateGeometry()
        self._update_stat_section_ui(key, entry.get("count"))
        if hasattr(self, "_stats_page"):
            self._stats_page.layout().invalidate()
        if not self._compact and self.isVisible():
            # Espera a que Qt aplique el cambio de visibilidad antes de medir la altura.
            QTimer.singleShot(0, self._animate_layout)

    def _build_stats_page(self):
        page = QWidget()
        page.setObjectName("page")
        page.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._stats_page = page
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 4, 8)
        lay.setSpacing(8)

        cards = QHBoxLayout()
        cards.setSpacing(8)
        self.stat_today_value, card = self._make_stat_card(tr("Enfoque hoy"))
        cards.addWidget(card, 1)
        self.stat_streak_value, card = self._make_stat_card(tr("Racha"))
        cards.addWidget(card, 1)
        self.stat_distractions_value, card = self._make_stat_card(tr("Distracciones"))
        cards.addWidget(card, 1)
        lay.addLayout(cards)

        # Desplegables: Meta diaria, Últimos 7 días, Distracciones frecuentes e Historial
        self._stat_sections = {}

        self.goal_card, goal_lay = self._make_stat_section("goal", "Meta diaria")
        goal_header = QHBoxLayout()
        goal_header.setContentsMargins(0, 0, 0, 0)
        goal_header.addStretch(1)
        self.daily_goal_label = QLabel("")
        self.daily_goal_label.setObjectName("statCaption")
        goal_header.addWidget(self.daily_goal_label)
        goal_lay.addLayout(goal_header)
        self.daily_goal_bar = QProgressBar()
        self.daily_goal_bar.setObjectName("goalProgress")
        self.daily_goal_bar.setRange(0, 1000)
        self.daily_goal_bar.setValue(0)
        self.daily_goal_bar.setTextVisible(False)
        self.daily_goal_bar.setFixedHeight(6)
        goal_lay.addWidget(self.daily_goal_bar)
        lay.addWidget(self.goal_card)

        self.week_card, week_lay = self._make_stat_section("week", "Últimos 7 días")
        week_header = QHBoxLayout()
        week_header.setContentsMargins(0, 0, 0, 0)
        week_header.addStretch(1)
        self.week_total_label = QLabel("")
        self.week_total_label.setObjectName("statCaption")
        week_header.addWidget(self.week_total_label)
        week_lay.addLayout(week_header)
        self.week_chart = WeekChart()
        week_lay.addWidget(self.week_chart)
        lay.addWidget(self.week_card)

        top_card, top_lay = self._make_stat_section("top", "Distracciones frecuentes")
        self.top_distractions_layout = QVBoxLayout()
        self.top_distractions_layout.setContentsMargins(0, 2, 0, 0)
        self.top_distractions_layout.setSpacing(2)
        top_lay.addLayout(self.top_distractions_layout)
        lay.addWidget(top_card)

        hist_card, hist_lay = self._make_stat_section("history", "Historial de sesiones")
        self.history_layout = QVBoxLayout()
        self.history_layout.setContentsMargins(0, 2, 0, 0)
        self.history_layout.setSpacing(2)
        hist_lay.addLayout(self.history_layout)
        lay.addWidget(hist_card)

        hint = QLabel(tr("Se guarda al completar cada sesión de enfoque."))
        hint.setObjectName("hintLabel")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)
        lay.addStretch(1)

        self.set_stats(0, 0, 0)
        return page

    def _build_settings_page(self):
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(0)

        appearance = QLabel(tr("Apariencia"))
        appearance.setObjectName("groupLabel")
        lay.addWidget(appearance)
        lay.addSpacing(7)

        accent_row = QHBoxLayout()
        accent_row.setSpacing(8)
        accent_label = QLabel(tr("Color de acento"))
        accent_label.setObjectName("groupLabel")
        accent_row.addWidget(accent_label)
        accent_row.addStretch(1)
        self._accent_group = QButtonGroup(self)
        self._accent_group.setExclusive(True)
        self._accent_buttons = {}
        for key in theme.ACCENT_KEYS:
            name_es, color = theme.ACCENTS[key]
            swatch = QPushButton()
            swatch.setObjectName("accentSwatch")
            swatch.setCheckable(True)
            swatch.setChecked(key == self._accent)
            swatch.setFixedSize(24, 24)
            swatch.setCursor(Qt.PointingHandCursor)
            swatch.setFocusPolicy(Qt.NoFocus)
            swatch.setToolTip(tr(name_es))
            swatch.setStyleSheet(
                "QPushButton { background: %s; border: 2px solid transparent; border-radius: 12px; padding: 0; }"
                "QPushButton:checked { border: 2px solid %s; }" % (color, theme.c("text"))
            )
            swatch.clicked.connect(lambda _checked=False, k=key: self._on_accent_clicked(k))
            self._accent_group.addButton(swatch)
            self._accent_buttons[key] = swatch
            accent_row.addWidget(swatch)
        lay.addLayout(accent_row)
        lay.addSpacing(14)

        background_row = QHBoxLayout()
        background_row.setSpacing(8)
        background_label = QLabel(tr("Fondo"))
        background_label.setObjectName("groupLabel")
        background_row.addWidget(background_label)
        background_row.addStretch(1)
        self.background_combo = QComboBox()
        for key in theme.BACKGROUND_KEYS:
            self.background_combo.addItem(tr(theme.BACKGROUNDS[key]), key)
        bg_idx = self.background_combo.findData(self._background)
        if bg_idx >= 0:
            self.background_combo.setCurrentIndex(bg_idx)
        self.background_combo.setFixedWidth(130)
        self.background_combo.setFocusPolicy(Qt.NoFocus)
        self.background_combo.setCursor(Qt.PointingHandCursor)
        self.background_combo.currentIndexChanged.connect(self._on_background_changed)
        background_row.addWidget(self.background_combo)
        lay.addLayout(background_row)
        lay.addSpacing(14)

        language_row = QHBoxLayout()
        language_row.setSpacing(8)
        language_label = QLabel(tr("Idioma"))
        language_label.setObjectName("groupLabel")
        language_row.addWidget(language_label)
        language_row.addStretch(1)
        self.language_combo = QComboBox()
        self.language_combo.addItem("Español", "es")
        self.language_combo.addItem("English", "en")
        idx = self.language_combo.findData(self._language)
        if idx >= 0:
            self.language_combo.setCurrentIndex(idx)
        self.language_combo.setFixedWidth(130)
        self.language_combo.setFocusPolicy(Qt.NoFocus)
        self.language_combo.setCursor(Qt.PointingHandCursor)
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        language_row.addWidget(self.language_combo)
        lay.addLayout(language_row)
        lay.addSpacing(14)

        self.spin_daily_goal = self._add_spin_row(
            lay, tr("Meta diaria de enfoque"), "min", LIMITS["daily_goal_minutes"], self._daily_goal
        )
        self.spin_daily_goal.setSingleStep(15)
        self.spin_daily_goal.valueChanged.connect(self._on_daily_goal_changed)
        lay.addSpacing(12)

        hotkeys_label = QLabel(tr("Atajos globales"))
        hotkeys_label.setObjectName("groupLabel")
        lay.addWidget(hotkeys_label)
        lay.addSpacing(7)

        self.hotkey_start_btn = self._add_hotkey_row(lay, tr("Iniciar / Pausar"), "start", self._hotkey_start)
        lay.addSpacing(8)
        self.hotkey_pill_btn = self._add_hotkey_row(lay, tr("Vista píldora"), "pill", self._hotkey_pill)
        lay.addSpacing(4)
        hotkeys_hint = QLabel(tr("Pulsa un atajo y presiona la combinación nueva. Esc cancela."))
        hotkeys_hint.setObjectName("hintLabel")
        hotkeys_hint.setWordWrap(True)
        lay.addWidget(hotkeys_hint)
        lay.addSpacing(8)

        version = QLabel(tr("Versión {version} - Creado por Eduardo Ortega", version=APP_VERSION))
        version.setObjectName("hintLabel")
        version.setAlignment(Qt.AlignCenter)
        lay.addWidget(version)
        lay.addStretch(1)
        return page

    def _add_hotkey_row(self, parent_layout, label_text, kind, combo):
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(label_text)
        label.setObjectName("groupLabel")
        row.addWidget(label)
        row.addStretch(1)
        button = HotkeyButton(combo)
        button.hotkeyCaptured.connect(lambda c, k=kind: self.hotkeyChanged.emit(k, c))
        row.addWidget(button)
        parent_layout.addLayout(row)
        return button

    def set_hotkeys(self, start_combo, pill_combo):
        self._hotkey_start = clean_hotkey(start_combo, "Ctrl+Alt+S")
        self._hotkey_pill = clean_hotkey(pill_combo, "Ctrl+Alt+P")
        self.hotkey_start_btn.set_combo(self._hotkey_start)
        self.hotkey_pill_btn.set_combo(self._hotkey_pill)

    def _make_stat_card(self, caption):
        frame = QFrame()
        frame.setObjectName("statCard")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(2)
        value = QLabel("—")
        value.setObjectName("statValue")
        cap = QLabel(caption)
        cap.setObjectName("statCaption")
        lay.addWidget(value)
        lay.addWidget(cap)
        return value, frame

    # ------------------------------------------------------------------ reglas activas (acordeón)
    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _elide(self, text, width, pixel_size=11):
        font = QFont("Segoe UI")
        font.setPixelSize(pixel_size)
        metrics = QFontMetrics(font)
        return metrics.elidedText(str(text or ""), Qt.ElideRight, max(20, int(width)))

    def _list_row(self, title, sub, buttons, icon=None):
        frame = QFrame()
        frame.setObjectName("listRow")
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row = QHBoxLayout(frame)
        row.setContentsMargins(8, 5, 6, 5)
        row.setSpacing(6)
        if icon is not None:
            icon_label = QLabel()
            icon_label.setFixedSize(18, 18)
            icon_label.setAlignment(Qt.AlignCenter)
            icon_label.setPixmap(icon.pixmap(16, 16))
            row.addWidget(icon_label, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        title_label = QLabel(title)
        title_label.setObjectName("listTitle")
        title_label.setToolTip(title)
        title_label.setMinimumWidth(0)
        title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        sub_label = QLabel(sub)
        sub_label.setObjectName("listSub")
        sub_label.setToolTip(sub)
        sub_label.setMinimumWidth(0)
        sub_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        col.addWidget(title_label)
        col.addWidget(sub_label)
        row.addLayout(col, 1)
        for button in buttons:
            if isinstance(button, QWidget):
                row.addWidget(button, 0, Qt.AlignVCenter)
                continue
            text, callback = button
            btn = QPushButton(text)
            btn.setObjectName("miniBtn")
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            if callback is None:
                btn.setEnabled(False)
            else:
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _checked=False, f=callback: f())
            row.addWidget(btn, 0, Qt.AlignVCenter)
        return frame

    def _active_rules(self):
        if self._guard_mode == "whitelist":
            return list(self._whitelist)
        return list(self._blocked_sites) + list(self._blocked_apps)

    def _is_app_rule(self, rule):
        text = str(rule or "").lower()
        return text.endswith(".exe") or "\\" in text

    def _rule_icon(self, rule, is_app):
        if is_app:
            exe = str(rule or "").lower()
            path = ""
            for item in self._open_windows:
                if str(item.get("exe", "")).lower() == exe:
                    path = item.get("path", "")
                    break
            icon = exe_icon(path) if path else None
            if icon is None:
                try:
                    icon = QFileIconProvider().icon(QFileInfo(exe))
                    if icon is not None and icon.isNull():
                        icon = None
                except Exception:
                    icon = None
            return icon
        host, _path = _host_path(rule)
        if host and "." in host:
            icon = self._favicons.icon(host)
            if icon is not None:
                return icon
            return browser_fallback_icon(host[:1].upper() or "?")
        return browser_fallback_icon("#")

    def _rule_row(self, rule, is_app):
        frame = QFrame()
        frame.setObjectName("listRow")
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row = QHBoxLayout(frame)
        row.setContentsMargins(8, 6, 6, 6)
        row.setSpacing(7)
        icon = self._rule_icon(rule, is_app)
        if icon is not None:
            icon_label = QLabel()
            icon_label.setFixedSize(18, 18)
            icon_label.setAlignment(Qt.AlignCenter)
            icon_label.setPixmap(icon.pixmap(16, 16))
            row.addWidget(icon_label, 0, Qt.AlignTop)
        label = QLabel(str(rule))
        label.setObjectName("ruleText")
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        label.setToolTip(str(rule))
        row.addWidget(label, 1, Qt.AlignVCenter)
        remove_btn = QPushButton("\u00d7")
        remove_btn.setObjectName("ruleRemove")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.setFocusPolicy(Qt.NoFocus)
        remove_btn.setToolTip(tr("Eliminar regla"))
        remove_btn.clicked.connect(lambda _checked=False, r=rule: self._remove_rule(r))
        row.addWidget(remove_btn, 0, Qt.AlignVCenter)
        return frame

    def _render_rules(self):
        if not hasattr(self, "rules_list_layout"):
            return
        self._clear_layout(self.rules_list_layout)
        rules = self._active_rules()
        if not rules:
            self.rules_list_layout.addWidget(self._placeholder(tr("Sin reglas activas.")))
            return
        for rule in rules:
            is_app = self._is_app_rule(rule) if self._guard_mode == "whitelist" else (rule in self._blocked_apps)
            self.rules_list_layout.addWidget(self._rule_row(rule, is_app))

    def _update_rules_ui(self):
        if not hasattr(self, "rules_toggle_btn"):
            return
        count = len(self._active_rules())
        arrow = "\u25be" if self._rules_open else "\u25b8"
        self.rules_toggle_btn.setText(tr("Reglas activas ({count}) {arrow}", count=count, arrow=arrow))
        if self._guard_mode == "whitelist":
            self.rule_input.setPlaceholderText(tr("Sitio, ruta o programa.exe a permitir"))
            self.presets_btn.setEnabled(False)
            self.presets_btn.setToolTip(tr("Los presets solo se aplican a la Lista Negra"))
        else:
            self.rule_input.setPlaceholderText(tr("Sitio, ruta o programa.exe"))
            self.presets_btn.setEnabled(True)
            self.presets_btn.setToolTip(tr("Añadir reglas rápidas a la Lista Negra"))
        self._render_rules()

    def _toggle_rules(self):
        self._rules_open = not self._rules_open
        self.rules_body.setVisible(self._rules_open)
        self._update_rules_ui()

    def _add_rule_item(self, raw, to_whitelist=None):
        raw = str(raw or "").strip()
        if not raw:
            return ""
        if to_whitelist is None:
            to_whitelist = self._guard_mode == "whitelist"
        if to_whitelist:
            entries = clean_whitelist([raw])
            if not entries:
                return ""
            entry = entries[0]
            added = entry not in self._whitelist
            if added:
                self._whitelist.append(entry)
                self.whitelistChanged.emit(list(self._whitelist))
        elif self._is_app_rule(raw):
            entries = clean_apps([raw])
            if not entries:
                return ""
            entry = entries[0]
            added = entry not in self._blocked_apps
            if added:
                self._blocked_apps.append(entry)
                self.appsChanged.emit(list(self._blocked_apps))
        else:
            entries = clean_sites([raw])
            if not entries:
                return ""
            entry = entries[0]
            added = entry not in self._blocked_sites
            if added:
                self._blocked_sites.append(entry)
                self.blocklistChanged.emit(list(self._blocked_sites))
        self._update_rules_ui()
        return entry

    def _remove_rule(self, rule):
        changed = False
        if self._guard_mode == "whitelist":
            if rule in self._whitelist:
                self._whitelist.remove(rule)
                self.whitelistChanged.emit(list(self._whitelist))
                changed = True
        elif rule in self._blocked_apps:
            self._blocked_apps.remove(rule)
            self.appsChanged.emit(list(self._blocked_apps))
            changed = True
        elif rule in self._blocked_sites:
            self._blocked_sites.remove(rule)
            self.blocklistChanged.emit(list(self._blocked_sites))
            changed = True
        if changed:
            self._update_rules_ui()
            self._render_open_windows()
            self._render_browser_tabs()

    def _on_manual_add(self):
        raw = self.rule_input.text().strip()
        entry = self._add_rule_item(raw)
        if not entry:
            return
        self.rule_input.clear()
        self._show_toast("\u2713 " + tr("{entry} agregado", entry=entry))

    def _flash_added(self, button, entry):
        try:
            if hasattr(button, "mark_added"):
                button.mark_added()
            else:
                button.setText("\u2713")
                button.setEnabled(False)
        except RuntimeError:
            pass
        self._show_toast("\u2713 " + tr("{entry} agregado", entry=entry))
        QTimer.singleShot(1500, self._rerender_after_add)

    def _rerender_after_add(self):
        self._render_open_windows()
        self._render_browser_tabs()

    def _show_toast(self, text):
        if not hasattr(self, "_toast"):
            return
        self._toast.setWordWrap(False)
        self._toast.setMaximumWidth(16777215)
        self._toast.setText(text)
        self._toast.adjustSize()
        max_width = max(120, self.width() - 24)
        if self._toast.width() > max_width:
            self._toast.setWordWrap(True)
            self._toast.setFixedWidth(max_width)
            self._toast.adjustSize()
        self._toast.show()
        self._toast.raise_()
        self._position_toast()
        self._toast_timer.start(1600)

    def _position_toast(self):
        if not hasattr(self, "_toast") or not self._toast.isVisible():
            return
        x = max(4, (self.width() - self._toast.width()) // 2)
        y = max(4, self.height() - self._toast.height() - 10)
        self._toast.move(x, y)

    def _add_rule(self, rule, to_whitelist=False):
        return self._add_rule_item(rule, to_whitelist=to_whitelist)

    def _add_app(self, exe, to_whitelist=False):
        return self._add_rule_item(exe, to_whitelist=to_whitelist)

    def _add_app_from_button(self, button, exe, to_whitelist):
        entry = self._add_rule_item(exe, to_whitelist=to_whitelist)
        if entry:
            self._flash_added(button, entry)

    def _add_rule_from_button(self, button, rule, to_whitelist):
        entry = self._add_rule_item(rule, to_whitelist=to_whitelist)
        if entry:
            self._flash_added(button, entry)

    def _apply_preset(self, label):
        if self._guard_mode == "whitelist":
            return
        rules = []
        for name, preset_rules in BLOCK_PRESETS:
            if name == label:
                rules = list(preset_rules)
                break
        merged = clean_sites(list(self._blocked_sites) + rules)
        if merged != self._blocked_sites:
            self._blocked_sites = merged
            self.blocklistChanged.emit(list(self._blocked_sites))
        self._update_rules_ui()
        self._show_toast("\u2713 " + tr("{entry} agregado", entry=tr(label)))

    def _tab_add_button(self, host, path, keyword, to_whitelist):
        default_rule = host or keyword
        action_word = tr("Permitir") if to_whitelist else tr("Bloquear")
        tooltip = (
            tr("{action} dominio (la flecha permite ruta exacta o título)", action=action_word)
            if host
            else tr("{action} título", action=action_word)
        )
        menu = QMenu(self)

        def default_cb(_checked=False, w=to_whitelist, r=default_rule):
            self._add_rule_from_button(button, r, w)

        button = SplitAddButton(default_cb if default_rule else None, menu, tooltip)
        full = f"{host}/{path}" if host and path else ""
        if full:
            action = menu.addAction(tr("+ Ruta exacta"))
            action.triggered.connect(
                lambda _checked=False, b=button, r=full, w=to_whitelist: self._add_rule_from_button(b, r, w)
            )
        if keyword:
            action = menu.addAction(tr("+ Título"))
            action.triggered.connect(
                lambda _checked=False, b=button, r=keyword, w=to_whitelist: self._add_rule_from_button(b, r, w)
            )
        if menu.isEmpty():
            empty = menu.addAction(tr("Sin opciones"))
            empty.setEnabled(False)
        return button

    def _render_open_windows(self):
        self._clear_layout(self.windows_layout)
        mode_white = self._guard_mode == "whitelist"
        rows = []
        for item in self._open_windows:
            exe = item.get("exe", "")
            title = item.get("title", "")
            if not exe:
                continue
            icon = exe_icon(item.get("path", ""))
            if mode_white:
                if match_app(exe, self._whitelist):
                    buttons = [(tr("Permitido"), None)]
                else:
                    button = QPushButton(tr("+ Permitir"))
                    button.setObjectName("miniBtn")
                    button.setCursor(Qt.PointingHandCursor)
                    button.setFocusPolicy(Qt.NoFocus)
                    button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                    button.clicked.connect(
                        lambda _checked=False, b=button, e=exe: self._add_app_from_button(b, e, True)
                    )
                    buttons = [button]
            elif exe in self._blocked_apps:
                buttons = [(tr("Bloqueado"), None)]
            else:
                button = QPushButton(tr("+ Bloquear"))
                button.setObjectName("miniBtn")
                button.setCursor(Qt.PointingHandCursor)
                button.setFocusPolicy(Qt.NoFocus)
                button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                button.clicked.connect(
                    lambda _checked=False, b=button, e=exe: self._add_app_from_button(b, e, False)
                )
                buttons = [button]
            rows.append(self._list_row(self._elide(exe, 172), self._elide(title, 172), buttons, icon))
        if rows:
            for row in rows:
                self.windows_layout.addWidget(row)
        elif self._scan_done:
            self.windows_layout.addWidget(self._placeholder(tr("No hay programas abiertos.")))
        else:
            self.windows_layout.addWidget(self._placeholder(tr("Pulsa Actualizar para escanear.")))
        self._update_list_section_ui("windows")

    def _render_browser_tabs(self):
        self._clear_layout(self.tabs_layout)
        mode_white = self._guard_mode == "whitelist"
        rows = []
        for item in self._browser_tabs:
            title = item.get("title", "")
            url = item.get("full_url") or item.get("url", "")
            browser = item.get("browser", "")
            host, path = _host_path(url)
            icon = self._favicons.icon(host) if host else None
            if icon is None:
                icon = browser_fallback_icon(browser)
            if host:
                if mode_white:
                    if match_url(url, title, self._whitelist):
                        buttons = [(tr("Permitido"), None)]
                    else:
                        buttons = [self._tab_add_button(host, path, _title_keyword(title), True)]
                else:
                    if match_url(url, title, self._blocked_sites):
                        buttons = [(tr("Bloqueado"), None)]
                    else:
                        buttons = [self._tab_add_button(host, path, _title_keyword(title), False)]
                sub = f"{browser} · {host}/{path}" if path else f"{browser} · {host}"
            else:
                keyword = _title_keyword(title)
                sub = f"{browser}{tr(' · sin URL')}"
                if keyword:
                    is_allowed = bool(match_url("", title, self._whitelist))
                    is_blocked = bool(match_url("", title, self._blocked_sites))
                    if mode_white:
                        if is_allowed:
                            buttons = [(tr("Permitido"), None)]
                        else:
                            buttons = [self._tab_add_button("", "", keyword, True)]
                    elif is_blocked:
                        buttons = [(tr("Bloqueado"), None)]
                    else:
                        buttons = [self._tab_add_button("", "", keyword, False)]
                else:
                    buttons = [(tr("Sin URL"), None)]
            rows.append(
                self._list_row(self._elide(title, 182), self._elide(sub, 182, 10), buttons, icon)
            )
        if rows:
            for row in rows:
                self.tabs_layout.addWidget(row)
        elif self._scan_done:
            self.tabs_layout.addWidget(self._placeholder(tr("No hay pestañas de navegador abiertas.")))
        else:
            self.tabs_layout.addWidget(self._placeholder(tr("Pulsa Actualizar para escanear.")))
        self._update_list_section_ui("tabs")

    def _refresh_open(self):
        if self._scanner is not None and self._scanner.isRunning():
            return
        for button in (self.refresh_windows_btn, self.refresh_tabs_btn):
            button.setText(tr("Buscando…"))
            button.setEnabled(False)
        scanner = OpenItemsScanner(self)
        scanner.scanned.connect(self._on_scanned)
        scanner.finished.connect(self._on_scan_finished)
        self._scanner = scanner
        scanner.start()

    def _on_scanned(self, windows, tabs):
        self._open_windows = list(windows)
        self._browser_tabs = list(tabs)
        self._scan_done = True
        self._render_open_windows()
        self._render_browser_tabs()
        self._render_rules()

    def _on_scan_finished(self):
        for button in (self.refresh_windows_btn, self.refresh_tabs_btn):
            button.setText(tr("Actualizar"))
            button.setEnabled(True)

    def stop_scanner(self):
        scanner = self._scanner
        if scanner is not None and scanner.isRunning():
            scanner.stop()
            scanner.wait(2500)

    def _apply_time_preset(self, focus, short_break, long_break):
        self.spin_focus.setValue(int(focus))
        self.spin_break.setValue(int(short_break))
        self.spin_long.setValue(int(long_break))

    # ------------------------------------------------------------------ pública
    def place_default(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.right() - self.width() - 24, area.top() + 24)

    @property
    def is_compact(self):
        return self._compact

    def focus_minutes(self):
        return self._focus

    def break_minutes(self):
        return self._break

    def blocked_sites(self):
        return list(self._blocked_sites)

    def blocked_apps(self):
        return list(self._blocked_apps)

    def whitelist(self):
        return list(self._whitelist)

    def set_phase(self, phase):
        self._phase = phase
        self.phase_label.setText(tr("DESCANSO") if phase == "break" else tr("ENFOQUE"))
        self._update_pause_lock_tooltips()
        self._update_colors()

    def set_running(self, running, can_resume=False):
        self._running = bool(running)
        self._can_resume = bool(can_resume)
        if running:
            self.primary_btn.setText(tr("Pausar"))
        elif can_resume:
            self.primary_btn.setText(tr("Reanudar"))
        else:
            self.primary_btn.setText(tr("Iniciar"))
        self._update_pause_lock_tooltips()
        self._update_colors()

    def set_commitment(self, enabled):
        self._commitment = bool(enabled)
        self.commitment_chip.blockSignals(True)
        self.commitment_chip.setChecked(self._commitment)
        self.commitment_chip.blockSignals(False)
        if not self._commitment:
            self._cancel_hold()
        self._update_pause_lock_tooltips()

    def show_toast(self, text):
        self._show_toast(text)

    def _update_pause_lock_tooltips(self):
        if self._hold_required("primary"):
            self.primary_btn.setToolTip(tr("Mantén presionado 2 s para pausar"))
        else:
            self.primary_btn.setToolTip("")
        if self._hold_required("reset"):
            self.reset_btn.setToolTip(tr("Mantén presionado 2 s para reiniciar"))
        else:
            self.reset_btn.setToolTip("")

    def _hold_required(self, which):
        if not self._commitment or self._phase != "focus":
            return False
        if which == "primary":
            return self._running
        return self._running or self._can_resume

    def _hold_press(self, which):
        self._hold_done = ""
        if not self._hold_required(which):
            return
        self._hold_kind = which
        self._hold_clock.restart()
        self.hold_bar.setValue(0)
        self.hold_bar.show()
        self._hold_timer.start()

    def _hold_tick(self):
        if not self._hold_kind:
            self._hold_timer.stop()
            return
        elapsed = self._hold_clock.elapsed()
        if elapsed >= HOLD_MS:
            kind = self._hold_kind
            self._hold_kind = ""
            self._hold_timer.stop()
            self.hold_bar.hide()
            self.hold_bar.setValue(0)
            self._hold_done = kind
            self.holdCompleted.emit(kind)
            return
        self.hold_bar.setValue(int(elapsed / HOLD_MS * 100))

    def _hold_release(self, which):
        if self._hold_kind == which:
            self._cancel_hold()

    def _cancel_hold(self):
        self._hold_kind = ""
        self._hold_timer.stop()
        self.hold_bar.hide()
        self.hold_bar.setValue(0)

    def _on_primary_clicked(self):
        if self._hold_done == "primary":
            self._hold_done = ""
            return
        if self._hold_required("primary"):
            return
        self.startClicked.emit()

    def _on_reset_clicked(self):
        if self._hold_done == "reset":
            self._hold_done = ""
            return
        if self._hold_required("reset"):
            return
        self.resetClicked.emit()

    def set_time(self, remaining, total):
        text = format_time(remaining)
        self.time_label.setText(text)
        self.pill_time_label.setText(text)
        fraction = 0.0 if total <= 0 else max(0.0, min(1.0, 1.0 - remaining / total))
        self.progress.setValue(int(round(fraction * 1000)))
        if self._prebreak:
            self.prebreak_label.setText(tr("Descanso en {time}", time=format_time(remaining)))
        if self._compact:
            target = self._pill_width()
            if target != self.width():
                self._apply_view(True, smooth=False)

    def set_alert(self, active, text=""):
        """Muestra u oculta la alerta roja. El texto completo lo compone el controlador."""
        active = bool(active)
        if active:
            self.alert_label.setText(text)
        else:
            self.alert_label.setText("")
        if active == self._alert:
            self._update_colors()
            return
        self._alert = active
        self._sync_auto_expand()
        self._update_colors()

    def set_prebreak(self, active, remaining=0.0):
        active = bool(active)
        if active == self._prebreak:
            if active:
                self.prebreak_label.setText(tr("Descanso en {time}", time=format_time(remaining)))
            return
        self._prebreak = active
        if active:
            self.prebreak_label.setText(tr("Descanso en {time}", time=format_time(remaining)))
            self.prebreak_banner.show()
        else:
            self.prebreak_banner.hide()
        self._sync_auto_expand()
        self._update_colors()

    def set_update_available(self, version):
        version = str(version or "").strip()
        if not version:
            return
        self._update_version = version
        tag = version if version.lower().startswith("v") else f"v{version}"
        self.update_label.setText(tr("Nueva versión {tag} disponible", tag=tag))
        self.update_banner.show()
        self._animate_layout()

    def _on_update_close(self):
        version = self._update_version
        self.update_banner.hide()
        self._animate_layout()
        if version:
            self.updateDismissed.emit(version)

    def _format_session_time(self, timestamp, date_text):
        dt = None
        try:
            dt = datetime.fromisoformat(str(timestamp))
        except (TypeError, ValueError):
            dt = None
        if dt is None:
            try:
                dt = datetime.strptime(str(date_text), "%Y-%m-%d")
            except (TypeError, ValueError):
                return str(date_text or "")
        if get_language() == "en":
            return dt.strftime("%b %d, %H:%M")
        return dt.strftime("%d/%m %H:%M")

    def _session_summary(self, minutes, distractions):
        count = max(0, int(distractions))
        count_text = tr("{n} distracción" if count == 1 else "{n} distracciones", n=count)
        return f"{format_focus_minutes(minutes)} · {count_text}"

    def set_stats(
        self,
        today_minutes,
        streak_days,
        distractions_avoided,
        week=None,
        daily_goal=None,
        top_distractions=None,
        recent_sessions=None,
    ):
        self.stat_today_value.setText(format_focus_minutes(today_minutes))
        days = int(streak_days)
        self.stat_streak_value.setText(tr("1 día") if days == 1 else tr("{days} días", days=days))
        self.stat_distractions_value.setText(str(int(distractions_avoided)))
        week = week or []
        self.week_chart.set_week(week)
        total = 0.0
        for item in week:
            if not isinstance(item, dict):
                continue
            try:
                total += max(0.0, float(item.get("minutes", 0)))
            except (TypeError, ValueError):
                pass
        self.week_total_label.setText(tr("Total: {value}", value=format_focus_minutes(total)))

        goal = int(daily_goal if daily_goal is not None else self._daily_goal)
        goal = max(1, goal)
        try:
            today_value = max(0.0, float(today_minutes))
        except (TypeError, ValueError):
            today_value = 0.0
        fraction = max(0.0, min(1.0, today_value / float(goal)))
        self.daily_goal_bar.setValue(int(round(fraction * 1000)))
        reached = today_value >= goal - 1e-9
        self.daily_goal_label.setText(f"{format_focus_minutes(today_value)} / {format_focus_minutes(goal)}" + ("  \u2713" if reached else ""))
        self.goal_card.setToolTip(tr("Meta cumplida ✓") if reached else "")

        self._clear_layout(self.top_distractions_layout)
        top_distractions = top_distractions or []
        if not top_distractions:
            self.top_distractions_layout.addWidget(self._placeholder(tr("No hay distracciones registradas.")))
        else:
            for entry in top_distractions[:3]:
                if not isinstance(entry, dict):
                    continue
                rule = str(entry.get("rule", ""))
                count = int(entry.get("count", 0) or 0)
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                name_label = QLabel(self._elide(rule, 228, 11))
                name_label.setObjectName("listTitle")
                name_label.setToolTip(rule)
                row.addWidget(name_label, 1)
                count_label = QLabel(f"\u00d7{count}")
                count_label.setObjectName("listSub")
                row.addWidget(count_label)
                self.top_distractions_layout.addLayout(row)

        self._clear_layout(self.history_layout)
        recent_sessions = recent_sessions or []
        if not recent_sessions:
            self.history_layout.addWidget(self._placeholder(tr("No hay sesiones todavía.")))
        else:
            for entry in recent_sessions[:5]:
                if not isinstance(entry, dict):
                    continue
                when_text = self._format_session_time(entry.get("timestamp"), entry.get("date"))
                try:
                    minutes = float(entry.get("duration_minutes", 0) or 0)
                except (TypeError, ValueError):
                    minutes = 0.0
                try:
                    distractions = int(entry.get("distractions", 0) or 0)
                except (TypeError, ValueError):
                    distractions = 0
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                when_label = QLabel(when_text)
                when_label.setObjectName("listTitle")
                row.addWidget(when_label, 1)
                summary_label = QLabel(self._session_summary(minutes, distractions))
                summary_label.setObjectName("listSub")
                row.addWidget(summary_label)
                self.history_layout.addLayout(row)

        top_count = len([e for e in top_distractions[:3] if isinstance(e, dict)])
        history_count = len([e for e in recent_sessions[:5] if isinstance(e, dict)])
        for key, count in (("top", top_count), ("history", history_count)):
            entry = getattr(self, "_stat_sections", {}).get(key)
            if entry is not None:
                entry["count"] = count
                self._update_stat_section_ui(key, count)

        # La página de Stats ya no tiene scroll propio: si cambia el contenido visible,
        # se ajusta la altura del panel para que ninguna tarjeta quede cortada.
        if (
            hasattr(self, "_stats_page")
            and self.stack.currentWidget() is self._stats_page
            and not self._compact
            and self.isVisible()
        ):
            self._animate_layout()

    def set_volume_percent(self, percent):
        percent = max(0, min(100, int(percent)))
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(percent)
        self.volume_slider.blockSignals(False)
        self.volume_value.setText(f"{percent}%")

    def set_muted(self, muted, emit=False):
        self._muted = bool(muted)
        self.mute_btn.setText("\U0001f507" if self._muted else "\U0001f50a")
        self.mute_btn.setToolTip(tr("Activar sonido") if self._muted else tr("Silenciar"))
        if emit:
            self.mutedToggled.emit(self._muted)

    def set_pill_opacity(self, value):
        value = max(PILL_OPACITY_MIN, min(1.0, float(value)))
        self._pill_opacity = value
        percent = int(round(value * 100))
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(percent)
        self.opacity_slider.blockSignals(False)
        self.opacity_value.setText(f"{percent}%")
        if self._compact:
            self.setWindowOpacity(value)
        self._update_pill_tooltip()

    def set_compact(self, compact, smooth=False):
        self._restore_compact = False
        self._apply_view(bool(compact), smooth=smooth)

    def toggle_compact(self):
        self.set_compact(not self._compact, smooth=True)

    def _pill_width(self):
        """Ancho justo según el contenido visible: avatar, tiempo y texto del objetivo."""
        if hasattr(self, "pill_content") and self.pill_content.layout() is not None:
            width = self.pill_content.layout().sizeHint().width()
            if width > 0:
                return max(76, min(WIDGET_WIDTH, int(width) + 2))
        return PILL_WIDTH

    def _avatar_state(self):
        if self._alert:
            return "alert"
        if self._prebreak:
            return "prebreak"
        if self._phase == "break":
            return "break"
        if self._running:
            return "focus"
        if self._can_resume or self.primary_btn.text() in (tr("Pausar"), tr("Reanudar")):
            return "paused"
        return "idle"

    def _update_goal_display(self):
        self.pill_goal_label.setText(_short(self._goal, 24) if self._goal else "")
        self.pill_goal_label.setVisible(bool(self._goal))
        self._update_pill_tooltip()

    def goal(self):
        return self._goal

    def commitment(self):
        return self._commitment

    def guard_mode(self):
        return self._guard_mode

    # ------------------------------------------------------------------ perfiles
    _BUILTIN_PROFILES = ("Personalizado", "Estudio Profundo", "Trabajo Normal")

    def _profile_label(self, name):
        return tr(name) if name in self._BUILTIN_PROFILES else name

    def _profile_key(self, label):
        for name in self._BUILTIN_PROFILES:
            if tr(name) == label:
                return name
        return label

    def _refresh_profile_combo(self):
        names = list(self._profiles.keys())
        active = self._active_profile or "Personalizado"
        if active not in names:
            names.append(active)
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for name in names:
            self.profile_combo.addItem(self._profile_label(name))
        self.profile_combo.setCurrentText(self._profile_label(active))
        self.profile_combo.blockSignals(False)
        self.profile_combo.setToolTip(
            tr("Perfil: {name} (se guarda automáticamente)", name=self._profile_label(active))
        )

    def set_profiles(self, profiles, active):
        self._profiles = dict(profiles or {})
        self._active_profile = str(active or "Personalizado")
        self._refresh_profile_combo()

    def _on_profile_selected(self, name):
        name = self._profile_key(name)
        if not name or name == self._active_profile:
            return
        if name not in self._profiles:
            return
        self._active_profile = name
        self.profileChanged.emit(name)

    def _show_profile_menu(self):
        menu = QMenu(self)
        new_action = menu.addAction(tr("Nuevo perfil…"))
        new_action.triggered.connect(self._on_new_profile)
        rename_action = menu.addAction(tr("Renombrar…"))
        rename_action.triggered.connect(self._on_rename_profile)
        delete_action = menu.addAction(tr("Eliminar"))
        delete_action.setEnabled(self._active_profile in self._profiles and len(self._profiles) > 1)
        delete_action.triggered.connect(self._on_delete_profile)
        menu.exec(self.profile_menu_btn.mapToGlobal(QPoint(0, self.profile_menu_btn.height())))

    def _exec_top_dialog(self, dialog):
        """Muestra un diálogo por encima del widget flotante siempre visible."""
        if not (dialog.windowFlags() & Qt.WindowStaysOnTopHint):
            dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        dialog.setWindowModality(Qt.ApplicationModal)
        QTimer.singleShot(0, lambda d=dialog: (d.raise_(), d.activateWindow()))
        return dialog.exec()

    def _prompt_text(self, title, label, text=""):
        dialog = ProfileNameDialog(self, title, label, text)
        dialog.adjustSize()
        geo = self.frameGeometry()
        x = max(0, geo.center().x() - dialog.width() // 2)
        y = max(0, geo.top() + 70)
        dialog.move(x, y)
        code = self._exec_top_dialog(dialog)
        return dialog.value(), code == QDialog.Accepted

    def _show_warning(self, title, text):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(title)
        box.setText(text)
        self._exec_top_dialog(box)

    def _show_info(self, title, text):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(title)
        box.setText(text)
        self._exec_top_dialog(box)

    def _ask_question(self, title, text):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No)
        return self._exec_top_dialog(box) == QMessageBox.Yes

    def _on_new_profile(self):
        name, ok = self._prompt_text(tr("Nuevo perfil"), tr("Nombre del perfil:"))
        if not ok:
            return
        name = name.strip()[:40]
        if not name:
            return
        if name in self._profiles:
            self._show_warning(tr("Nuevo perfil"), tr("Ya existe un perfil con ese nombre."))
            return
        self.profileCreateRequested.emit(name)

    def _on_rename_profile(self):
        old = self._active_profile
        new, ok = self._prompt_text(tr("Renombrar perfil"), tr("Nuevo nombre:"), old)
        if not ok:
            return
        new = new.strip()[:40]
        if not new or new == old:
            return
        if new in self._profiles:
            self._show_warning(tr("Renombrar perfil"), tr("Ya existe un perfil con ese nombre."))
            return
        self.profileRenameRequested.emit(old, new)

    def _on_delete_profile(self):
        name = self._active_profile
        if name not in self._profiles or len(self._profiles) <= 1:
            self._show_info(tr("Eliminar perfil"), tr("Debe quedar al menos un perfil."))
            return
        if self._ask_question(tr("Eliminar perfil"), tr("¿Eliminar el perfil '{name}'?", name=self._profile_label(name))):
            self.profileDeleteRequested.emit(name)

    def reload_from_config(self, cfg):
        """Copia la configuración (perfil aplicado) a todos los controles sin emitir señales."""
        self._cfg = cfg
        self._focus = int(cfg["focus_minutes"])
        self._break = int(cfg["break_minutes"])
        mode = cfg.get("guard_mode", "blacklist")
        self._guard_mode = mode if mode in ("blacklist", "whitelist") else "blacklist"
        self._tab_action = cfg.get("tab_action", "switch")
        self._app_action = cfg.get("app_action", "minimize")
        self._commitment = bool(cfg.get("commitment_mode", True))
        self._hotkey_start = clean_hotkey(cfg.get("hotkey_start"), "Ctrl+Alt+S")
        self._hotkey_pill = clean_hotkey(cfg.get("hotkey_pill"), "Ctrl+Alt+P")
        self._goal = str(cfg.get("goal", "") or "")
        self._profiles = dict(cfg.get("profiles", {}) or {})
        self._active_profile = str(cfg.get("active_profile", "Personalizado") or "Personalizado")
        for spin, value in (
            (self.spin_focus, self._focus),
            (self.spin_break, self._break),
            (self.spin_long, int(cfg["long_break_minutes"])),
            (self.spin_every, int(cfg["long_break_every"])),
            (self.spin_prebreak, int(cfg["prebreak_seconds"])),
            (self.spin_grace, int(cfg["grace_seconds"])),
        ):
            spin.blockSignals(True)
            spin.setValue(int(value))
            spin.blockSignals(False)
        for minutes, chip in self._focus_chips.items():
            chip.setChecked(minutes == self._focus)
        for minutes, chip in self._break_chips.items():
            chip.setChecked(minutes == self._break)
        for value, chip in self._mode_chips.items():
            chip.setChecked(value == self._guard_mode)
        for value, chip in self._tab_action_chips.items():
            chip.setChecked(value == self._tab_action)
        for value, chip in self._app_action_chips.items():
            chip.setChecked(value == self._app_action)
        self._blocked_sites = clean_sites(cfg.get("blocked_sites", []))
        self._blocked_apps = clean_apps(cfg.get("blocked_apps", []))
        self._whitelist = clean_whitelist(cfg.get("whitelist", []))
        self.commitment_chip.blockSignals(True)
        self.commitment_chip.setChecked(self._commitment)
        self.commitment_chip.blockSignals(False)
        self._cancel_hold()
        self._update_pause_lock_tooltips()
        if hasattr(self, "hotkey_start_btn"):
            self.set_hotkeys(self._hotkey_start, self._hotkey_pill)
        self.goal_edit.blockSignals(True)
        self.goal_edit.setText(self._goal)
        self.goal_edit.blockSignals(False)
        try:
            self._daily_goal = max(15, min(720, int(cfg.get("daily_goal_minutes", self._daily_goal) or self._daily_goal)))
        except (TypeError, ValueError):
            pass
        if hasattr(self, "spin_daily_goal"):
            self.spin_daily_goal.blockSignals(True)
            self.spin_daily_goal.setValue(self._daily_goal)
            self.spin_daily_goal.blockSignals(False)
        self._refresh_profile_combo()
        self._update_goal_display()
        self._update_rules_ui()
        self._render_open_windows()
        self._render_browser_tabs()
        if self._compact:
            self._apply_view(True, smooth=False)
        else:
            self._animate_layout()

    def _on_goal_edited(self):
        goal = self.goal_edit.text().strip()[:120]
        if goal == self._goal and self.goal_edit.text() == goal:
            return
        self._goal = goal
        self.goal_edit.setText(goal)
        self._update_goal_display()
        if self._compact:
            self._apply_view(True, smooth=True)
        else:
            self._animate_layout()
        self.goalChanged.emit(goal)

    def _on_commitment_clicked(self):
        self._commitment = bool(self.commitment_chip.isChecked())
        if not self._commitment:
            self._cancel_hold()
        self._update_pause_lock_tooltips()
        self.commitmentChanged.emit(self._commitment)

    # ------------------------------------------------------------------ vista / animación
    def _expanded_height(self):
        page = self.stack.currentWidget()
        if page is not None and page.layout() is not None:
            # Activar los layouts asegura que un aviso recién mostrado cuente en la altura.
            page.layout().activate()
            self.stack.setFixedHeight(page.layout().sizeHint().height())
        if self.expanded_content.layout() is not None:
            self.expanded_content.layout().activate()
        self.layout().activate()
        return self.layout().sizeHint().height()

    def _fit_height(self):
        if self._compact:
            return
        self.setFixedWidth(WIDGET_WIDTH)
        self.setFixedHeight(self._expanded_height())

    def _animate_layout(self):
        """Reajusta la altura de la vista expandida con una animación suave."""
        if self._compact or not self.isVisible():
            self._fit_height()
            return
        target_w = WIDGET_WIDTH
        target_h = self._expanded_height()
        if self.size() == QSize(target_w, target_h):
            self._fit_height()
            return
        self._animate_to(target_w, target_h, 1.0)

    def _apply_view(self, compact, smooth=False):
        self._compact = compact
        if compact:
            self.expanded_content.hide()
            self.pill_content.show()
            target_w, target_h = self._pill_width(), PILL_HEIGHT
        else:
            self.pill_content.hide()
            self.expanded_content.show()
            target_w = WIDGET_WIDTH
            target_h = self._expanded_height()
        self._update_colors()
        self._update_pill_tooltip()
        target_opacity = self._pill_opacity if compact else 1.0
        if smooth and self.isVisible() and self.size() != QSize(target_w, target_h):
            self._animate_to(target_w, target_h, target_opacity)
        else:
            self._finish_view(target_w, target_h)

    def _animate_to(self, target_w, target_h, target_opacity):
        start_geo = self.geometry()
        end_geo = QRect(start_geo.topLeft(), QSize(target_w, target_h))
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        group = QParallelAnimationGroup(self)
        geo = QPropertyAnimation(self, b"geometry", group)
        geo.setDuration(220)
        geo.setStartValue(start_geo)
        geo.setEndValue(end_geo)
        geo.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(geo)
        if abs(self.windowOpacity() - target_opacity) > 0.01:
            fade = QPropertyAnimation(self, b"windowOpacity", group)
            fade.setDuration(200)
            fade.setStartValue(self.windowOpacity())
            fade.setEndValue(target_opacity)
            group.addAnimation(fade)
        group.finished.connect(lambda: self._finish_view(target_w, target_h))
        if self._anim_group is not None:
            try:
                self._anim_group.stop()
            except Exception:
                pass
        self._anim_group = group
        group.start()

    def _finish_view(self, target_w, target_h):
        self.setFixedWidth(target_w)
        self.setFixedHeight(target_h)
        self.setWindowOpacity(self._pill_opacity if self._compact else 1.0)
        self._update_colors()

    def _sync_auto_expand(self):
        """Solo el aviso pre-descanso expande; una alerta de Focus Guard mantiene la píldora."""
        want_expanded = self._prebreak
        if want_expanded and self._compact:
            self._restore_compact = True
            self._apply_view(False, smooth=True)
        elif not want_expanded and self._restore_compact:
            self._restore_compact = False
            if not self._compact:
                self._apply_view(True, smooth=True)
            else:
                self._fit_height()
        elif not self._compact:
            self._animate_layout()

    # ------------------------------------------------------------------ colores
    def _dot_color(self):
        if self._alert:
            return DOT_COLORS["alert"]
        if self._prebreak:
            return DOT_COLORS["warn"]
        if self._phase == "break":
            return DOT_COLORS["break"]
        if self._running:
            return DOT_COLORS["running"]
        if self._can_resume or self.primary_btn.text() in (tr("Pausar"), tr("Reanudar")):
            return DOT_COLORS["paused"]
        return DOT_COLORS["idle"]

    def _update_colors(self):
        state = self._avatar_state()
        self.avatar.set_state(state)
        self.pill_avatar.set_state(state)
        self.avatar.setToolTip(
            {
                "alert": tr("Distracción detectada"),
                "prebreak": tr("Pre-descanso"),
                "break": tr("Descanso"),
                "focus": tr("Enfoque"),
                "paused": tr("En pausa"),
                "idle": tr("Listo"),
            }.get(state, tr("Enfoque"))
        )
        if self._alert:
            progress_color = "#ff5a5f"
        elif self._prebreak:
            progress_color = "#ffb020"
        elif self._phase == "break":
            progress_color = "#ff8a5c"
        else:
            progress_color = theme.c("accent")
        self.progress.setStyleSheet(_progress_style(progress_color))
        self.update()

    def _update_pill_tooltip(self):
        percent = int(round(self._pill_opacity * 100))
        tip = tr("Opacidad {percent}% · usa la rueda del ratón para ajustarla", percent=percent)
        if self._goal:
            tip = tr("Objetivo: {goal}\n{rest}", goal=self._goal, rest=tip)
        self.pill_content.setToolTip(tip)

    # ------------------------------------------------------------------ interna
    def _set_page(self, index, fit=True):
        if self._dragging:
            return
        self.stack.setCurrentIndex(index)
        for i, tab in enumerate(self._tabs):
            tab.setChecked(i == index)
        if fit and not self._compact:
            self._animate_layout()

    def _on_focus_chip(self, minutes):
        self._focus = minutes
        for value, chip in self._focus_chips.items():
            chip.setChecked(value == minutes)
        self.spin_focus.blockSignals(True)
        self.spin_focus.setValue(int(minutes))
        self.spin_focus.blockSignals(False)
        self.focusMinutesChanged.emit(int(minutes))

    def _on_break_chip(self, minutes):
        self._break = minutes
        for value, chip in self._break_chips.items():
            chip.setChecked(value == minutes)
        self.spin_break.blockSignals(True)
        self.spin_break.setValue(int(minutes))
        self.spin_break.blockSignals(False)
        self.breakMinutesChanged.emit(int(minutes))

    def _on_spin_focus(self, value):
        self._focus = int(value)
        for minutes, chip in self._focus_chips.items():
            chip.setChecked(minutes == self._focus)
        self.focusMinutesChanged.emit(int(value))

    def _on_spin_break(self, value):
        self._break = int(value)
        for minutes, chip in self._break_chips.items():
            chip.setChecked(minutes == self._break)
        self.breakMinutesChanged.emit(int(value))

    def _on_guard_mode_clicked(self, key):
        if key not in ("blacklist", "whitelist"):
            return
        self._guard_mode = key
        for value, chip in self._mode_chips.items():
            chip.setChecked(value == key)
        self.guardModeChanged.emit(key)
        self._update_rules_ui()
        self._render_open_windows()
        self._render_browser_tabs()

    def _on_favicon_loaded(self, domain):
        if self._browser_tabs:
            self._render_browser_tabs()
        if self._active_rules():
            self._render_rules()

    def _on_tab_action_clicked(self, key):
        self._tab_action = key
        for value, chip in self._tab_action_chips.items():
            chip.setChecked(value == key)
        self.tabActionChanged.emit(key)

    def _on_app_action_clicked(self, key):
        self._app_action = key
        for value, chip in self._app_action_chips.items():
            chip.setChecked(value == key)
        self.appActionChanged.emit(key)

    def _on_volume_slider(self, value):
        self.volume_value.setText(f"{int(value)}%")
        self.volumeChanged.emit(int(value))

    def _on_opacity_slider(self, value):
        self._pill_opacity = max(PILL_OPACITY_MIN, min(1.0, int(value) / 100.0))
        self.opacity_value.setText(f"{int(value)}%")
        if self._compact:
            self.setWindowOpacity(self._pill_opacity)
        self._update_pill_tooltip()
        self.pillOpacityChanged.emit(int(value))

    def _on_mute_clicked(self):
        self.set_muted(not self._muted, emit=True)

    def _on_accent_clicked(self, key):
        if key not in theme.ACCENTS or key == self._accent:
            return
        self.apply_accent(key)
        self.accentChanged.emit(self._accent)

    def _style_accent_swatches(self):
        border = theme.c("text")
        for key, swatch in getattr(self, "_accent_buttons", {}).items():
            color = theme.ACCENTS[key][1]
            swatch.setStyleSheet(
                "QPushButton { background: %s; border: 2px solid transparent; border-radius: 12px; padding: 0; }"
                "QPushButton:checked { border: 2px solid %s; }" % (color, border)
            )
            swatch.blockSignals(True)
            swatch.setChecked(key == self._accent)
            swatch.blockSignals(False)

    def _apply_theme(self):
        self.setStyleSheet(theme.apply(STYLE))
        self.pill_goal_label.setStyleSheet(f"color: {theme.c('pill_text')};")
        self._style_accent_swatches()
        for edit in self.findChildren(QLineEdit):
            if edit.isClearButtonEnabled():
                button = edit.findChild(QToolButton)
                if button is not None:
                    button.setIcon(clear_button_icon())
        self._update_colors()
        if hasattr(self, "week_chart"):
            self.week_chart.update()
        self.avatar.update()
        self.pill_avatar.update()
        self.update()

    def apply_accent(self, key):
        theme.set_accent(key)
        self._accent = theme.current_accent()
        self._apply_theme()

    def apply_background(self, key):
        theme.set_background(key)
        self._background = theme.current_background()
        self._apply_theme()

    def _on_background_changed(self, index):
        key = self.background_combo.itemData(index)
        if not key or key == self._background:
            return
        self.apply_background(key)
        self.backgroundChanged.emit(self._background)

    def _on_language_changed(self, index):
        code = self.language_combo.itemData(index)
        if not code or code == self._language:
            return
        self.languageChanged.emit(code)
        self._show_toast(tr("Idioma guardado. Reinicia Focus para aplicarlo."))

    def _on_daily_goal_changed(self, value):
        self._daily_goal = max(15, min(720, int(value)))
        self.dailyGoalChanged.emit(self._daily_goal)

    # ------------------------------------------------------------------ eventos
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._alert:
            bg = QColor(theme.c("bg_alert"))
            border = QColor(theme.c("border_alert"))
            width = 1.8
        elif self._prebreak:
            bg = QColor(theme.c("banner_bg"))
            border = QColor(theme.c("border_warn"))
            width = 1.8
        else:
            bg = QColor(theme.c("bg"))
            border = QColor(theme.c("border"))
            width = 1.0
        if self._compact:
            rect = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
            path = QPainterPath()
            path.addRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)
        else:
            rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            path = QPainterPath()
            path.addRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)
        painter.fillPath(path, bg)
        painter.setPen(QPen(border, width))
        painter.drawPath(path)

    def _drag_allowed_at(self, pos):
        """Solo la barra superior o zonas vacías: no roba clics a campos, botones ni listas."""
        if self._compact:
            return True
        child = self.childAt(pos)
        if child is None:
            return True
        if pos.y() > 48:
            return False
        blocked_types = (QPushButton, QToolButton, QLineEdit, QComboBox, QSpinBox, QSlider, QScrollArea)
        current = child
        while current is not None and current is not self:
            if isinstance(current, blocked_types):
                return False
            current = current.parentWidget()
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_allowed_at(event.position().toPoint()):
            self._drag_candidate = True
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            event.accept()
        else:
            self._drag_candidate = False
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_candidate and (event.buttons() & Qt.LeftButton):
            global_pos = event.globalPosition().toPoint()
            if not self._dragging:
                if (global_pos - self._press_global).manhattanLength() < QApplication.startDragDistance():
                    event.accept()
                    return
                self._dragging = True
            self.move(global_pos - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        was_dragging = self._dragging
        self._drag_candidate = False
        self._dragging = False
        self._drag_offset = None
        if was_dragging:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_toast()

    def mouseDoubleClickEvent(self, event):
        # Doble clic en la píldora vuelve a la vista expandida.
        if self._compact and event.button() == Qt.LeftButton:
            self.set_compact(False, smooth=True)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if self._compact:
            step = 5 if event.angleDelta().y() > 0 else -5
            percent = int(round(self._pill_opacity * 100)) + step
            percent = max(int(round(PILL_OPACITY_MIN * 100)), min(100, percent))
            self.set_pill_opacity(percent / 100.0)
            self.pillOpacityChanged.emit(percent)
            event.accept()
            return
        super().wheelEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        if self._compact:
            self._hover_timer.stop()
            self.set_compact(False, smooth=True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._compact:
            return
        self._hover_timer.start()

    def _on_hover_leave_timeout(self):
        if self._compact or not self.isVisible() or self._prebreak:
            return
        if self._dragging or self._hold_kind:
            self._hover_timer.start()
            return
        if QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() is not None:
            self._hover_timer.start()
            return
        if QApplication.mouseButtons() != Qt.NoButton:
            self._hover_timer.start()
            return
        if self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            return
        self.set_compact(True, smooth=True)

    def closeEvent(self, event):
        event.accept()
        self.hideRequested.emit()
