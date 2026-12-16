"""Pantalla de bloqueo oscura a pantalla completa para los descansos (v2).

Incluye hora actual, frase de descanso activo que rota en cada descanso,
multimonitor, foco forzado cada 500 ms y desbloqueo de emergencia de 5 s.
"""
import time

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

import win32api
import win32con
import win32gui
import win32process

from i18n import tr
import theme
from ui import format_time

EMERGENCY_HOLD_MS = 5000
FOCUS_ENFORCE_MS = 500

BREAK_TIPS = (
    "Mira a lo lejos durante 20 segundos para relajar la vista.",
    "Estira los brazos por encima de la cabeza y respira profundo.",
    "Inclina la cabeza hacia un lado y luego hacia el otro, despacio.",
    "Ponte de pie y estira la espalda durante unos segundos.",
    "Parpadea varias veces y deja que los ojos descansen de la pantalla.",
    "Lleva los hombros hacia atrás y suéltalos con calma.",
    "Camina un poco y vuelve a sentarte con la espalda recta.",
    "Gira la cabeza despacio hacia ambos lados para soltar el cuello.",
    "Junta las manos detrás de la espalda y abre el pecho.",
    "Bebe un poco de agua y estira las manos y los dedos.",
)

LOCK_STYLE = """
QWidget#lockRoot { background-color: #07080b; }
QLabel { background: transparent; color: #f2f4f8; font-family: 'Segoe UI'; }
QProgressBar#lockProgress { background: #1b1e26; border: none; border-radius: 2px; }
QProgressBar#lockProgress::chunk { background: #6c8cff; border-radius: 2px; }
QProgressBar#holdBar { background: transparent; border: none; }
QProgressBar#holdBar::chunk { background: #ff5a5f; border-radius: 2px; }
QPushButton#emergency {
    background: transparent; color: #4a5162; border: none;
    font-family: 'Segoe UI'; font-size: 12px; padding: 8px 14px; border-radius: 8px;
}
QPushButton#emergency:hover { color: #8a93a6; }
"""


class LockWindow(QWidget):
    """Ventana de bloqueo de un monitor. La primaria muestra el temporizador."""

    emergencyUnlocked = Signal()

    def __init__(self, screen, primary=False, phrase=""):
        super().__init__(None)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("lockRoot")
        self.setStyleSheet(theme.apply(LOCK_STYLE))
        self.setFocusPolicy(Qt.StrongFocus)
        self.setGeometry(screen.geometry())

        self._primary = primary
        self._phrase = phrase
        self._allow_close = False
        self._holding = False
        self._last_clock = ""
        self._hold_clock = QElapsedTimer()
        self._hold_timer = QTimer(self)
        self._hold_timer.setInterval(50)
        self._hold_timer.timeout.connect(self._hold_tick)

        self.time_label = None
        self.progress = None
        self.emergency_btn = None
        self.clock_label = None
        self.phrase_label = None
        self._hold_bar = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 36, 48, 30)
        layout.setSpacing(0)

        if not self._primary:
            hint = QLabel(tr("Descanso en curso"))
            hint.setAlignment(Qt.AlignCenter)
            hint.setStyleSheet("color: #2a2f3b; font-size: 22px; font-weight: 600;")
            layout.addStretch(1)
            layout.addWidget(hint)
            layout.addStretch(1)
            return

        # Hora actual en la esquina superior izquierda
        top = QHBoxLayout()
        self.clock_label = QLabel("")
        self.clock_label.setStyleSheet("color: #6b7385; font-size: 15px; font-weight: 600;")
        top.addWidget(self.clock_label)
        top.addStretch(1)
        layout.addLayout(top)
        layout.addStretch(5)

        caption = QLabel(tr("DESCANSO"))
        caption.setAlignment(Qt.AlignCenter)
        caption_font = QFont("Segoe UI")
        caption_font.setPixelSize(15)
        caption_font.setWeight(QFont.DemiBold)
        caption_font.setLetterSpacing(QFont.AbsoluteSpacing, 8)
        caption.setFont(caption_font)
        caption.setStyleSheet("color: #6b7385;")
        layout.addWidget(caption, 0, Qt.AlignHCenter)
        layout.addSpacing(16)

        self.time_label = QLabel("00:00")
        self.time_label.setAlignment(Qt.AlignCenter)
        time_font = QFont("Segoe UI")
        time_font.setPixelSize(146)
        time_font.setWeight(QFont.DemiBold)
        self.time_label.setFont(time_font)
        self.time_label.setStyleSheet("color: #f4f6fb;")
        layout.addWidget(self.time_label, 0, Qt.AlignHCenter)
        layout.addSpacing(24)

        self.progress = QProgressBar()
        self.progress.setObjectName("lockProgress")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedSize(440, 4)
        layout.addWidget(self.progress, 0, Qt.AlignHCenter)
        layout.addSpacing(14)

        remaining_caption = QLabel(tr("Tiempo restante para volver al enfoque"))
        remaining_caption.setAlignment(Qt.AlignCenter)
        remaining_caption.setStyleSheet("color: #5d6577; font-size: 13px;")
        layout.addWidget(remaining_caption, 0, Qt.AlignHCenter)
        layout.addSpacing(36)

        self.phrase_label = QLabel(self._phrase)
        self.phrase_label.setAlignment(Qt.AlignCenter)
        self.phrase_label.setWordWrap(True)
        self.phrase_label.setFixedWidth(560)
        self.phrase_label.setStyleSheet("color: #a7b0c2; font-size: 17px;")
        layout.addWidget(self.phrase_label, 0, Qt.AlignHCenter)

        layout.addStretch(8)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch(1)
        self._hold_bar = QProgressBar()
        self._hold_bar.setObjectName("holdBar")
        self._hold_bar.setRange(0, 100)
        self._hold_bar.setValue(0)
        self._hold_bar.setTextVisible(False)
        self._hold_bar.setFixedSize(120, 3)
        self._hold_bar.hide()
        bottom.addWidget(self._hold_bar, 0, Qt.AlignVCenter)
        self.emergency_btn = QPushButton(tr("Desbloqueo de emergencia"))
        self.emergency_btn.setObjectName("emergency")
        self.emergency_btn.setCursor(Qt.PointingHandCursor)
        self.emergency_btn.setFocusPolicy(Qt.NoFocus)
        self.emergency_btn.pressed.connect(self._hold_start)
        self.emergency_btn.released.connect(self._hold_cancel)
        bottom.addWidget(self.emergency_btn, 0, Qt.AlignVCenter)
        layout.addLayout(bottom)

    # ------------------------------------------------------------------ pública
    def update_time(self, remaining, total):
        if self.time_label is None:
            return
        self.time_label.setText(format_time(remaining))
        fraction = 0.0 if total <= 0 else max(0.0, min(1.0, 1.0 - remaining / total))
        self.progress.setValue(int(round(fraction * 1000)))

    def update_clock(self, text=None):
        if self.clock_label is None:
            return
        text = text or time.strftime("%H:%M")
        if text != self._last_clock:
            self._last_clock = text
            self.clock_label.setText(text)

    def force_close(self):
        self._hold_timer.stop()
        self._allow_close = True
        self.close()

    def closeEvent(self, event):
        if self._allow_close:
            event.accept()
        else:
            event.ignore()

    def keyPressEvent(self, event):
        event.ignore()

    # ------------------------------------------------------------------ emergencia
    def _hold_start(self):
        if self._holding or self.emergency_btn is None:
            return
        self._holding = True
        self._hold_clock.restart()
        self._hold_bar.setValue(0)
        self._hold_bar.show()
        self.emergency_btn.setText(tr("Mantén presionado… {elapsed} / 5.0 s", elapsed="0.0"))
        self._hold_timer.start()

    def _hold_tick(self):
        elapsed = self._hold_clock.elapsed()
        if elapsed >= EMERGENCY_HOLD_MS:
            self._reset_hold()
            self.emergencyUnlocked.emit()
            return
        self._hold_bar.setValue(int(elapsed / EMERGENCY_HOLD_MS * 100))
        self.emergency_btn.setText(tr("Mantén presionado… {elapsed} / 5.0 s", elapsed=f"{elapsed / 1000:.1f}"))

    def _hold_cancel(self):
        if self._holding:
            self._reset_hold()

    def _reset_hold(self):
        self._holding = False
        self._hold_timer.stop()
        if self._hold_bar is not None:
            self._hold_bar.hide()
            self._hold_bar.setValue(0)
        if self.emergency_btn is not None:
            self.emergency_btn.setText(tr("Desbloqueo de emergencia"))


class LockScreen(QObject):
    """Gestiona una LockWindow por monitor y recupera el foco cada 500 ms."""

    emergencyUnlocked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._windows = []
        self._primary = None
        self._active = False
        self._tip_index = 0
        self.last_tip = ""
        self._enforce_timer = QTimer(self)
        self._enforce_timer.setInterval(FOCUS_ENFORCE_MS)
        self._enforce_timer.timeout.connect(self._enforce_focus)

    @property
    def is_active(self):
        return self._active

    def _next_tip(self):
        tip = tr(BREAK_TIPS[self._tip_index % len(BREAK_TIPS)])
        self._tip_index += 1
        self.last_tip = tip
        return tip

    def apply_accent(self):
        for window in self._windows:
            try:
                window.setStyleSheet(theme.apply(LOCK_STYLE))
                window.update()
            except RuntimeError:
                pass

    def start(self, remaining, total):
        self.close()
        phrase = self._next_tip()
        primary_screen = QGuiApplication.primaryScreen()
        screens = list(QGuiApplication.screens())
        # La primaria se muestra al final para que quede encima y reciba el foco.
        screens.sort(key=lambda s: s is primary_screen)
        for screen in screens:
            is_primary = screen is primary_screen
            window = LockWindow(screen, primary=is_primary, phrase=phrase if is_primary else "")
            window.emergencyUnlocked.connect(self._on_emergency)
            window.show()
            if is_primary:
                self._primary = window
            self._windows.append(window)
        self._active = True
        self.update_time(remaining, total)
        self._enforce_timer.start()
        self._enforce_focus()

    def update_time(self, remaining, total):
        if self._primary is not None:
            self._primary.update_time(remaining, total)

    def close(self):
        self._enforce_timer.stop()
        windows, self._windows = self._windows, []
        self._primary = None
        self._active = False
        for window in windows:
            window.force_close()

    def _on_emergency(self):
        self.close()
        self.emergencyUnlocked.emit()

    def _enforce_focus(self):
        window = self._primary
        if window is None or not self._active:
            return
        window.update_clock()
        window.raise_()
        window.activateWindow()
        try:
            hwnd = int(window.winId())
            if win32gui.GetForegroundWindow() == hwnd or not win32gui.IsWindow(hwnd):
                return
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
        except Exception:
            pass
