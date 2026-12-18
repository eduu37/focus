"""Punto de entrada v5: perfiles, objetivo, avatar reactivo, atajos globales, Modo Compromiso y Focus Guard."""
import math
import os
import signal
import sys
import time

import win32gui
import win32process

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from audio import AudioManager
from config import apply_profile as apply_profile_to_config
from config import capture_profile, clean_hotkey, load_config, save_config
from guard import (
    FocusGuard,
    close_window,
    focus_window,
    match_app,
    minimize_window,
    send_tab_action,
)
from hotkeys import HotkeyFilter, SessionEventFilter
from i18n import set_language, tr
from lock_screen import LockScreen
from stats import compute_summary, load_stats, record_session
import theme
from ui import FocusWidget, format_time, make_app_icon
from updater import APP_VERSION, RELEASES_PAGE, UpdateChecker

POSTPONE_SECONDS = 300.0
PARTIAL_MIN_SECONDS = 60.0  # tiempo mínimo para guardar una sesión parcial

TRAY_MENU_STYLE = """
QMenu { background: #16181d; color: #e6e9f0; border: 1px solid #2a2f3a; padding: 4px;
        font-family: 'Segoe UI'; font-size: 12px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: #232a3d; }
QMenu::separator { height: 1px; background: #2a2f3a; margin: 4px 8px; }
"""


class AppController(QObject):
    TICK_MS = 200
    GRACE_TICK_MS = 100
    SAVE_DEBOUNCE_MS = 400
    FOCUS_DELAY_MS = 150  # espera tras enfocar el navegador antes de enviar las teclas

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg = load_config()
        set_language(self.cfg.get("language", "es"))
        theme.set_accent(self.cfg.get("accent", "blue"))
        theme.set_background(self.cfg.get("background", "dark"))
        self.audio = AudioManager(self.cfg)

        self.phase = "focus"  # "focus" | "break"
        self._quitting = False
        self.running = False
        self._started = False
        self._focus_recorded_elapsed = 0.0
        self.total = float(self.cfg["focus_minutes"] * 60)
        self.remaining = float(self.total)
        self._last_tick = 0.0
        self.focus_cycles = 0

        # Estado de la alerta de Focus Guard (advertencia con tiempo de gracia)
        self._alert_rule = ""
        self._alert_hwnd = 0
        self._alert_kind = ""
        self._alert_action = ""
        self._alert_mode = ""
        self._grace_deadline = 0.0
        self._last_alert_text = ""
        self._prebreak = False
        self.distractions_count = 0
        self.distraction_rules = {}

        self.widget = FocusWidget(self.cfg)
        self.guard = FocusGuard(
            self.cfg["blocked_sites"],
            self.cfg["blocked_apps"],
            self.cfg["whitelist"],
            mode=self.cfg["guard_mode"],
            commitment=self.cfg.get("commitment_mode", True),
        )
        self.lock = LockScreen()

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(self.TICK_MS)
        self.tick_timer.timeout.connect(self._tick)

        self.grace_timer = QTimer(self)
        self.grace_timer.setInterval(self.GRACE_TICK_MS)
        self.grace_timer.timeout.connect(self._on_grace_tick)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(self.SAVE_DEBOUNCE_MS)
        self.save_timer.timeout.connect(lambda: save_config(self.cfg))

        self.widget.startClicked.connect(self.toggle_start)
        self.widget.resetClicked.connect(self.reset)
        self.widget.holdCompleted.connect(self._on_hold_completed)
        self.widget.postponeClicked.connect(self.postpone_break)
        self.widget.hideRequested.connect(self._request_quit)
        self.widget.focusMinutesChanged.connect(self._on_focus_minutes)
        self.widget.breakMinutesChanged.connect(self._on_break_minutes)
        self.widget.longBreakMinutesChanged.connect(self._on_long_break_minutes)
        self.widget.longBreakEveryChanged.connect(self._on_long_break_every)
        self.widget.prebreakSecondsChanged.connect(self._on_prebreak_seconds)
        self.widget.graceSecondsChanged.connect(self._on_grace_seconds)
        self.widget.guardModeChanged.connect(self._on_guard_mode)
        self.widget.tabActionChanged.connect(self._on_tab_action)
        self.widget.appActionChanged.connect(self._on_app_action)
        self.widget.blocklistChanged.connect(self._on_blocklist_changed)
        self.widget.appsChanged.connect(self._on_apps_changed)
        self.widget.whitelistChanged.connect(self._on_whitelist_changed)
        self.widget.goalChanged.connect(self._on_goal_changed)
        self.widget.profileChanged.connect(self.apply_profile)
        self.widget.saveProfileRequested.connect(self.save_profile)
        self.widget.profileCreateRequested.connect(self.create_profile)
        self.widget.profileRenameRequested.connect(self.rename_profile)
        self.widget.profileDeleteRequested.connect(self.delete_profile)
        self.widget.commitmentChanged.connect(self._on_commitment_changed)
        self.widget.hotkeyChanged.connect(self._on_hotkey_changed)
        self.widget.volumeChanged.connect(self._on_volume_changed)
        self.widget.mutedToggled.connect(self._on_muted_toggled)
        self.widget.pillOpacityChanged.connect(self._on_pill_opacity_changed)
        self.widget.accentChanged.connect(self._on_accent_changed)
        self.widget.backgroundChanged.connect(self._on_background_changed)
        self.widget.languageChanged.connect(self._on_language_changed)
        self.widget.dailyGoalChanged.connect(self._on_daily_goal_changed)
        self.widget.updateDownloadRequested.connect(self._on_update_download)
        self.widget.updateDismissed.connect(self._on_update_dismissed)
        self.guard.distractionChanged.connect(self._on_distraction)
        self.lock.emergencyUnlocked.connect(self._on_emergency_unlock)

        self.hotkeys = HotkeyFilter(
            self._on_hotkey_start,
            self._on_hotkey_pill,
            self.cfg.get("hotkey_start"),
            self.cfg.get("hotkey_pill"),
        )
        try:
            self.hotkeys.register()
            self.app.installNativeEventFilter(self.hotkeys)
        except Exception:
            pass

        self.tray = None
        self.tray_menu = None
        self.tray_profile_menu = None
        self.tray_start_action = None
        self.tray_visibility_action = None
        self.tray_quit_action = None
        self._create_tray()

        # Aviso de actualizaciones: revisa al arrancar y cada 6 horas.
        self.update_url = RELEASES_PAGE
        self._notified_update = ""
        self.updates = UpdateChecker(APP_VERSION, self)
        self.updates.updateAvailable.connect(self._on_update_available)
        self.update_timer = QTimer(self)
        self.update_timer.setSingleShot(True)
        self.update_timer.setInterval(4000)
        self.update_timer.timeout.connect(self.updates.check)
        self.update_timer.start()
        self.update_repeat_timer = QTimer(self)
        self.update_repeat_timer.setInterval(6 * 60 * 60 * 1000)
        self.update_repeat_timer.timeout.connect(self.updates.check)
        self.update_repeat_timer.start()

        self._show_stats()
        self.widget.place_default()
        self.widget.show()
        self.widget.raise_()
        self._refresh_widget()

        # Pausa automática cuando Windows bloquea la sesión o suspende el equipo.
        self.session_events = SessionEventFilter(self._on_session_locked)
        try:
            self.app.installNativeEventFilter(self.session_events)
            self.session_events.attach(int(self.widget.winId()))
        except Exception:
            pass

    # ------------------------------------------------------------------ bandeja del sistema
    def _create_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        menu = QMenu()
        menu.setStyleSheet(theme.apply(TRAY_MENU_STYLE))
        self.tray_start_action = QAction(tr("Iniciar"), menu)
        self.tray_start_action.triggered.connect(self.toggle_start)
        menu.addAction(self.tray_start_action)
        self.tray_visibility_action = QAction(tr("Ocultar widget"), menu)
        self.tray_visibility_action.triggered.connect(self.toggle_widget_visibility)
        menu.addAction(self.tray_visibility_action)
        self.tray_profile_menu = menu.addMenu(tr("Perfil"))
        self.tray_profile_menu.setStyleSheet(theme.apply(TRAY_MENU_STYLE))
        self._rebuild_tray_profiles()
        menu.addSeparator()
        self.tray_quit_action = QAction(tr("Salir"), menu)
        self.tray_quit_action.triggered.connect(self._request_quit)
        menu.addAction(self.tray_quit_action)
        self.tray_menu = menu
        self.tray = QSystemTrayIcon(make_app_icon(), self)
        self.tray.setToolTip("Focus")
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _rebuild_tray_profiles(self):
        if self.tray_profile_menu is None:
            return
        self.tray_profile_menu.clear()
        active = self.cfg.get("active_profile", "")
        builtins = ("Personalizado", "Estudio Profundo", "Trabajo Normal")
        for name in self.cfg.get("profiles", {}):
            label = tr(name) if name in builtins else name
            action = QAction(label, self.tray_profile_menu)
            action.setCheckable(True)
            action.setChecked(name == active)
            action.triggered.connect(lambda _checked=False, n=name: self.apply_profile(n))
            self.tray_profile_menu.addAction(action)

    def _on_tray_activated(self, reason):
        if self.lock.is_active:
            return
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_widget_visibility()
        elif reason == QSystemTrayIcon.DoubleClick:
            self.show_widget()

    def _update_tray(self):
        if self.tray is None:
            return
        label = tr("Descanso") if self.phase == "break" else tr("Enfoque")
        self.tray.setToolTip(f"Focus · {label} · {format_time(self.remaining)}")
        if self.running:
            self.tray_start_action.setText(tr("Pausar"))
        elif self._started:
            self.tray_start_action.setText(tr("Reanudar"))
        else:
            self.tray_start_action.setText(tr("Iniciar"))
        self.tray_visibility_action.setText(tr("Ocultar widget") if self.widget.isVisible() else tr("Mostrar widget"))
        if self.tray_quit_action is not None:
            locked = self._commitment_active()
            self.tray_quit_action.setEnabled(not locked)
            self.tray_quit_action.setText(tr("Salir (bloqueado)") if locked else tr("Salir"))

    def show_widget(self, activate=True):
        if self.lock.is_active:
            return
        self.widget.show()
        self.widget.raise_()
        if activate:
            self.widget.activateWindow()
        self._update_tray()

    def hide_widget(self):
        if self.lock.is_active:
            return
        self.widget.hide()
        self._update_tray()

    def toggle_widget_visibility(self):
        if self.lock.is_active:
            return
        if self.widget.isVisible():
            self.hide_widget()
        else:
            self.show_widget()

    # ------------------------------------------------------------------ estado
    def _refresh_widget(self):
        can_resume = self._started and not self.running
        self.widget.set_phase(self.phase)
        self.widget.set_commitment(bool(self.cfg.get("commitment_mode", True)))
        self.widget.set_running(self.running, can_resume)
        self.widget.set_time(self.remaining, self.total)
        self._update_tray()

    def _stop_guard(self):
        if self.guard.isRunning():
            self.guard.stop()
            self.guard.wait(1500)

    def _push_rules(self):
        self.guard.set_rules(
            self.cfg["blocked_sites"],
            self.cfg["blocked_apps"],
            self.cfg["whitelist"],
            mode=self.cfg["guard_mode"],
            commitment=self.cfg.get("commitment_mode", True),
        )

    def _stop_session(self):
        """Detiene temporizador, gracia, Focus Guard, alertas y pantalla de bloqueo."""
        self.tick_timer.stop()
        self.grace_timer.stop()
        self._stop_guard()
        self._clear_alert()
        self._clear_prebreak()
        if self.lock.is_active:
            self.lock.close()

    # ------------------------------------------------------------------ aviso pre-descanso
    def _prebreak_threshold(self):
        return float(self.cfg["prebreak_seconds"])

    def _sync_prebreak(self):
        """Activa o desactiva el aviso ámbar de los últimos N segundos de enfoque."""
        threshold = self._prebreak_threshold()
        active = (
            self.phase == "focus"
            and self.running
            and threshold > 0
            and 0 < self.remaining <= threshold
        )
        if active:
            if not self._prebreak:
                self._prebreak = True
                self.audio.play("pre_break")
                # Si el widget estaba oculto en la bandeja, se muestra para avisar.
                if not self.widget.isVisible() and not self.lock.is_active:
                    self.show_widget(activate=False)
            self.widget.set_prebreak(True, self.remaining)
        elif self._prebreak:
            self._prebreak = False
            self.widget.set_prebreak(False)

    def _clear_prebreak(self):
        if self._prebreak:
            self._prebreak = False
            self.widget.set_prebreak(False)

    # ------------------------------------------------------------------ controles
    def _lock_message(self, text):
        if not self.widget.isVisible() and not self.lock.is_active:
            self.show_widget(activate=False)
        self.widget.show_toast(tr(text))

    def toggle_start(self):
        if self.running:
            if self._commitment_active():
                self._lock_message("Enfoque bloqueado: mantén presionado el botón para pausar")
                return
            self.pause()
        else:
            self.start_or_resume()

    def start_or_resume(self):
        new_session = False
        if self.phase == "focus":
            if self.remaining >= self.total - 0.5 or self.remaining <= 0.05:
                self.total = float(self.cfg["focus_minutes"] * 60)
                self.remaining = float(self.total)
                self.distractions_count = 0
                self.distraction_rules = {}
                self._focus_recorded_elapsed = 0.0
                new_session = True
        self.running = True
        self._started = True
        self._last_tick = time.monotonic()
        self.tick_timer.start()
        if self.phase == "focus":
            self._push_rules()
            if not self.guard.isRunning():
                self.guard.start()
            # No robar el foco: el programa activo debe seguir siendo el detectado por el Guard.
            self.show_widget(activate=False)
            if new_session:
                self.audio.play("focus_start")
        else:
            self.widget.hide()
            self.lock.start(self.remaining, self.total)
        self._sync_prebreak()
        self._refresh_widget()

    def pause(self):
        if not self.running:
            return
        self.running = False
        self.tick_timer.stop()
        if self.phase == "focus":
            self._record_focus_pending(PARTIAL_MIN_SECONDS)
            self._stop_guard()
            self._clear_alert()
            self._clear_prebreak()
        self._refresh_widget()

    def reset(self):
        if self._commitment_active():
            self._lock_message("Enfoque bloqueado: mantén presionado Reiniciar")
            return
        self._reset_session()

    def _reset_session(self):
        if self.phase == "focus" and self._started:
            self._record_focus_pending(PARTIAL_MIN_SECONDS)
        self._stop_session()
        self.phase = "focus"
        self.running = False
        self._started = False
        self._focus_recorded_elapsed = 0.0
        self.distractions_count = 0
        self.distraction_rules = {}
        self.focus_cycles = 0
        self.total = float(self.cfg["focus_minutes"] * 60)
        self.remaining = float(self.total)
        self.show_widget()
        self._refresh_widget()

    def postpone_break(self):
        """Botón '+5 min': alarga el enfoque para terminar lo que se esté haciendo."""
        threshold = self._prebreak_threshold()
        if not (self.phase == "focus" and self.running and threshold > 0 and self.remaining <= threshold):
            return
        self.remaining += POSTPONE_SECONDS
        self.total += POSTPONE_SECONDS
        self._last_tick = time.monotonic()
        self._clear_prebreak()
        self.widget.set_time(self.remaining, self.total)
        self._refresh_widget()

    def _request_quit(self):
        if self._commitment_active():
            self._lock_message("Enfoque bloqueado: no puedes salir mientras el enfoque esté activo")
            return
        self.quit()

    def _on_hold_completed(self, kind):
        if kind == "primary":
            self.pause()
        elif kind == "reset":
            self._reset_session()

    def quit(self):
        if self._quitting:
            return
        self._quitting = True
        self.tick_timer.stop()
        self.grace_timer.stop()
        self.save_timer.stop()
        if self.phase == "focus" and self._started:
            self._record_focus_pending(PARTIAL_MIN_SECONDS)
        self._stop_guard()
        try:
            self.hotkeys.unregister()
            self.app.removeNativeEventFilter(self.hotkeys)
        except Exception:
            pass
        try:
            self.session_events.detach()
            self.app.removeNativeEventFilter(self.session_events)
        except Exception:
            pass
        self.widget.stop_scanner()
        self.lock.close()
        save_config(self.cfg)
        self.widget.hide()
        if self.tray is not None:
            self.tray.hide()
        self.app.quit()

    # ------------------------------------------------------------------ temporizador
    def _tick(self):
        if not self.running:
            return
        now = time.monotonic()
        delta = max(0.0, now - self._last_tick)
        self._last_tick = now
        self.remaining = max(0.0, self.remaining - delta)
        if self.remaining <= 0.0:
            self.remaining = 0.0
            if self.phase == "focus":
                self._start_break()
            else:
                self._finish_break()
            return
        self.widget.set_time(self.remaining, self.total)
        if self.phase == "break" and self.lock.is_active:
            self.lock.update_time(self.remaining, self.total)
        self._sync_prebreak()
        self._update_tray()

    def _next_break_seconds(self):
        """Descanso largo cada N ciclos; descanso corto en el resto."""
        every = max(1, int(self.cfg["long_break_every"]))
        is_long = self.focus_cycles > 0 and self.focus_cycles % every == 0
        minutes = self.cfg["long_break_minutes"] if is_long else self.cfg["break_minutes"]
        return float(minutes) * 60.0

    def _start_break(self):
        self._stop_guard()
        self._clear_alert()
        self._clear_prebreak()
        self._record_completed_focus()
        self.phase = "break"
        self.running = True
        self.total = self._next_break_seconds()
        self.remaining = float(self.total)
        self._last_tick = time.monotonic()
        self.widget.set_phase("break")
        self.widget.set_running(True, False)
        self.widget.set_time(self.remaining, self.total)
        self.widget.hide()
        self.lock.start(self.remaining, self.total)
        self._update_tray()

    def _finish_break(self):
        self.tick_timer.stop()
        self.lock.close()
        self.phase = "focus"
        self.running = False
        self._started = False
        self.total = float(self.cfg["focus_minutes"] * 60)
        self.remaining = float(self.total)
        self._refresh_widget()
        self.show_widget()
        self.audio.play("break_end")

    def _record_focus_pending(self, minimum_seconds=0.0):
        """Guarda como sesión el enfoque aún no guardado (parcial o al completar)."""
        if self.phase != "focus" or not self._started:
            return
        elapsed = max(0.0, self.total - self.remaining)
        pending = elapsed - self._focus_recorded_elapsed
        if pending <= 0.05 or pending < minimum_seconds:
            return
        self._focus_recorded_elapsed = elapsed
        minutes = pending / 60.0
        data = record_session(
            minutes,
            self.distractions_count,
            distraction_rules=self.distraction_rules,
        )
        self.distractions_count = 0
        self.distraction_rules = {}
        self._show_stats(data)

    def _record_completed_focus(self):
        self.focus_cycles += 1
        self._record_focus_pending(0.0)
        self._focus_recorded_elapsed = 0.0
        self.distractions_count = 0
        self.distraction_rules = {}

    def _on_session_locked(self):
        """Windows bloqueó la pantalla o suspendió el equipo: se pausa el enfoque."""
        if self.phase == "focus" and self.running:
            self.pause()

    def _show_stats(self, data=None):
        data = data if data is not None else load_stats()
        summary = compute_summary(data)
        self.widget.set_stats(
            summary["today_minutes"],
            summary["streak_days"],
            summary["distractions_avoided"],
            summary.get("week", []),
            daily_goal=self.cfg.get("daily_goal_minutes", 120),
            top_distractions=summary.get("top_distractions", []),
            recent_sessions=summary.get("recent_sessions", []),
        )

    # ------------------------------------------------------------------ Focus Guard: advertencia + acción
    def _alert_text(self, seconds_left=None):
        kind, action, rule = self._alert_kind, self._alert_action, self._alert_rule
        white = self._alert_mode == "whitelist"
        if kind == "private":
            prefix = tr("Ventana privada bloqueada.")
            verb = tr("Cerrando") if action == "close" else tr("Minimizando")
        elif kind == "app":
            prefix = tr("Programa no permitido: {rule}.", rule=rule) if white else tr("Programa bloqueado: {rule}.", rule=rule)
            verb = tr("Cerrando") if action == "close" else tr("Minimizando")
        else:
            prefix = tr("Pestaña no permitida.") if white else tr("Pestaña distraída detectada.")
            if action == "warn":
                return tr("{prefix} {rule}. Solo advertencia.", prefix=prefix, rule=rule)
            verb = tr("Cerrando") if action == "close" else tr("Cambiando")
        seconds = int(seconds_left if seconds_left is not None else max(1, math.ceil(self._grace_deadline - time.monotonic())))
        return tr("{prefix} {verb} en {seconds}s…", prefix=prefix, verb=verb, seconds=max(1, seconds))

    def _show_alert_state(self):
        text = self._alert_text()
        if not self.widget._alert or text != self._last_alert_text:
            self._last_alert_text = text
            self.widget.set_alert(True, text)

    def _keep_grace_after_deactivation(self):
        """La cuenta atrás sigue si el usuario minimiza la ventana o interactúa con el widget."""
        if not (self.widget._alert and self._alert_kind and self._alert_action not in ("", "warn")):
            return False
        if not self.grace_timer.isActive():
            return False
        hwnd = self._alert_hwnd
        try:
            if not hwnd or not win32gui.IsWindow(hwnd):
                return False
            if win32gui.IsIconic(hwnd):
                return True
            fg = win32gui.GetForegroundWindow()
            if not fg:
                return False
            _, fg_pid = win32process.GetWindowThreadProcessId(fg)
            if fg_pid == os.getpid():
                return True
        except Exception:
            return False
        return False

    def _on_distraction(self, active, matched, detail, hwnd, kind="", mode=None):
        if not active:
            # Minimizar o maximizar la ventana alertada no cancela la acción pendiente.
            if self._keep_grace_after_deactivation():
                return
            self._clear_alert()
            return
        if not (self.phase == "focus" and self.running):
            return
        if self._alert_rule == matched and self.widget._alert:
            return
        self._alert_rule = matched
        try:
            self._alert_hwnd = int(hwnd or 0)
        except (TypeError, ValueError):
            self._alert_hwnd = 0
        if kind not in ("app", "tab", "private"):
            kind = "app" if match_app(detail, self.cfg["blocked_apps"]) else "tab"
        self._alert_mode = mode or self.cfg.get("guard_mode", "blacklist")
        action = self.cfg["app_action"] if kind in ("app", "private") else self.cfg["tab_action"]
        self._alert_kind = kind
        self._alert_action = action
        self.distractions_count += 1
        rule_key = str(matched or detail or "").strip()[:80]
        if rule_key:
            self.distraction_rules[rule_key] = self.distraction_rules.get(rule_key, 0) + 1
        self.audio.play("distraction")
        self._last_alert_text = ""
        self._grace_deadline = time.monotonic() + max(1, int(self.cfg["grace_seconds"]))
        self._show_alert_state()
        if action == "warn":
            self.grace_timer.stop()
        else:
            self.grace_timer.start()

    def _on_grace_tick(self):
        if not (self.widget._alert and self._alert_kind and self._alert_action != "warn"):
            self.grace_timer.stop()
            return
        if self._grace_deadline - time.monotonic() <= 0.05:
            self.grace_timer.stop()
            self._execute_alert_action()
            return
        self._show_alert_state()

    def _execute_alert_action(self):
        kind, action, hwnd = self._alert_kind, self._alert_action, self._alert_hwnd
        if action in ("", "warn"):
            return
        if kind == "tab" and not (self.widget.isVisible() and self.widget.isActiveWindow()):
            # Si el usuario ya no está en la ventana alertada (cambió de app), no se actúa.
            try:
                fg = win32gui.GetForegroundWindow()
                if fg and hwnd and fg != hwnd:
                    self._clear_alert()
                    return
            except Exception:
                pass
        if kind in ("app", "private"):
            ok = close_window(hwnd) if action == "close" else minimize_window(hwnd)
            self.guard.forget_state()
            self._clear_alert()
            if not ok:
                return
            return
        # Pestaña: asegurar el foco del navegador y luego enviar {Ctrl}w / {Ctrl}{Tab}.
        if not focus_window(hwnd):
            self._clear_alert()
            return
        QTimer.singleShot(self.FOCUS_DELAY_MS, lambda h=hwnd, a=action: self._send_tab_keys(h, a))

    def _send_tab_keys(self, hwnd, action):
        if not focus_window(hwnd):
            self._clear_alert()
            return
        send_tab_action(action)
        self.guard.forget_state()
        self._clear_alert()

    def _clear_alert(self):
        self.grace_timer.stop()
        self._alert_rule = ""
        self._alert_hwnd = 0
        self._alert_kind = ""
        self._alert_action = ""
        self._alert_mode = ""
        self._grace_deadline = 0.0
        self._last_alert_text = ""
        if self.widget._alert:
            self.widget.set_alert(False)

    # ------------------------------------------------------------------ atajos, perfiles y compromiso
    def _on_hotkey_start(self):
        if self.lock.is_active:
            return
        self.toggle_start()

    def _on_hotkey_pill(self):
        if self.lock.is_active:
            return
        self.widget.toggle_compact()

    def _commitment_active(self):
        """Modo Compromiso activo: enfoque iniciado (corriendo o en pausa)."""
        return bool(self.cfg.get("commitment_mode", True)) and self.phase == "focus" and self._started

    def _on_commitment_changed(self, enabled):
        self.cfg["commitment_mode"] = bool(enabled)
        save_config(self.cfg)
        self._push_rules()
        self._refresh_widget()

    def _on_hotkey_changed(self, kind, combo):
        if kind not in ("start", "pill"):
            return
        key = "hotkey_start" if kind == "start" else "hotkey_pill"
        other = "hotkey_pill" if kind == "start" else "hotkey_start"
        combo = clean_hotkey(combo, self.cfg[key])
        if combo == self.cfg.get(other):
            self.widget.show_toast(tr("Ese atajo ya está en uso"))
            self.widget.set_hotkeys(self.cfg["hotkey_start"], self.cfg["hotkey_pill"])
            return
        old = (self.cfg["hotkey_start"], self.cfg["hotkey_pill"])
        new_start = combo if kind == "start" else old[0]
        new_pill = combo if kind == "pill" else old[1]
        self.hotkeys.unregister()
        self.hotkeys.set_shortcuts(new_start, new_pill)
        registered = self.hotkeys.register()
        if len(registered) < 2:
            self.hotkeys.unregister()
            self.hotkeys.set_shortcuts(*old)
            self.hotkeys.register()
            self.widget.show_toast(tr("No se pudo usar ese atajo"))
            self.widget.set_hotkeys(*old)
            return
        self.cfg[key] = combo
        save_config(self.cfg)
        self.widget.set_hotkeys(self.cfg["hotkey_start"], self.cfg["hotkey_pill"])
        self.widget.show_toast(tr("Atajo guardado: {combo}", combo=combo))

    def _on_goal_changed(self, goal):
        self.cfg["goal"] = str(goal or "").strip()[:120]
        self.save_timer.start()

    def apply_profile(self, name):
        if not apply_profile_to_config(self.cfg, name):
            return
        save_config(self.cfg)
        self.widget.reload_from_config(self.cfg)
        self._push_rules()
        if self.phase == "focus" and not self.running and self.remaining >= self.total - 0.5:
            self.total = float(self.cfg["focus_minutes"] * 60)
            self.remaining = float(self.total)
            self._refresh_widget()
        self._rebuild_tray_profiles()
        self._update_tray()

    def save_profile(self, name):
        name = str(name or "").strip()[:40]
        if not name:
            return
        self.cfg.setdefault("profiles", {})
        self.cfg["profiles"][name] = capture_profile(self.cfg)
        self.cfg["active_profile"] = name
        save_config(self.cfg)
        self.widget.set_profiles(self.cfg["profiles"], name)
        self._rebuild_tray_profiles()

    def _save_active_profile(self):
        """Auto-guarda los cambios actuales en el perfil activo de config.json."""
        name = str(self.cfg.get("active_profile", "") or "").strip()
        if name:
            self.cfg.setdefault("profiles", {})[name] = capture_profile(self.cfg)
            if name not in self.widget._profiles:
                self.widget.set_profiles(self.cfg["profiles"], name)
        save_config(self.cfg)

    def create_profile(self, name):
        name = str(name or "").strip()[:40]
        if not name:
            return
        profiles = self.cfg.setdefault("profiles", {})
        if name in profiles:
            return
        profiles[name] = capture_profile(self.cfg)
        self.cfg["active_profile"] = name
        save_config(self.cfg)
        self.widget.set_profiles(profiles, name)
        self._rebuild_tray_profiles()

    def rename_profile(self, old_name, new_name):
        new_name = str(new_name or "").strip()[:40]
        old_name = str(old_name or "").strip()
        if not new_name or new_name == old_name:
            return
        profiles = self.cfg.setdefault("profiles", {})
        if new_name in profiles:
            return
        if old_name in profiles:
            profiles[new_name] = profiles.pop(old_name)
        else:
            profiles[new_name] = capture_profile(self.cfg)
        self.cfg["active_profile"] = new_name
        save_config(self.cfg)
        self.widget.set_profiles(profiles, new_name)
        self._rebuild_tray_profiles()

    def delete_profile(self, name):
        name = str(name or "").strip()
        profiles = self.cfg.setdefault("profiles", {})
        if name not in profiles or len(profiles) <= 1:
            return
        profiles.pop(name, None)
        if self.cfg.get("active_profile") == name:
            next_name = next(iter(profiles))
            self.apply_profile(next_name)
            return
        save_config(self.cfg)
        self.widget.set_profiles(profiles, self.cfg.get("active_profile", ""))
        self._rebuild_tray_profiles()

    # ------------------------------------------------------------------ eventos del widget
    def _on_focus_minutes(self, minutes):
        self.cfg["focus_minutes"] = int(minutes)
        self._save_active_profile()
        if self.phase == "focus" and not self.running and self.remaining >= self.total - 0.5:
            self.total = float(self.cfg["focus_minutes"] * 60)
            self.remaining = float(self.total)
            self._refresh_widget()

    def _on_break_minutes(self, minutes):
        self.cfg["break_minutes"] = int(minutes)
        self._save_active_profile()
        if self.phase == "break" and not self.running and self.remaining >= self.total - 0.5:
            self.total = float(self.cfg["break_minutes"] * 60)
            self.remaining = float(self.total)
            self._refresh_widget()

    def _on_long_break_minutes(self, minutes):
        self.cfg["long_break_minutes"] = int(minutes)
        self._save_active_profile()

    def _on_long_break_every(self, cycles):
        self.cfg["long_break_every"] = int(cycles)
        self._save_active_profile()

    def _on_prebreak_seconds(self, seconds):
        self.cfg["prebreak_seconds"] = int(seconds)
        self._save_active_profile()
        if self.phase == "focus" and self.running:
            self._sync_prebreak()

    def _on_grace_seconds(self, seconds):
        self.cfg["grace_seconds"] = int(seconds)
        self._save_active_profile()

    def _on_guard_mode(self, mode):
        mode = str(mode or "blacklist")
        self.cfg["guard_mode"] = mode if mode in ("blacklist", "whitelist") else "blacklist"
        self._save_active_profile()
        self._push_rules()

    def _on_tab_action(self, action):
        self.cfg["tab_action"] = str(action)
        self._save_active_profile()

    def _on_app_action(self, action):
        self.cfg["app_action"] = str(action)
        self._save_active_profile()

    def _on_blocklist_changed(self, sites):
        self.cfg["blocked_sites"] = list(sites)
        self._save_active_profile()
        self._push_rules()

    def _on_apps_changed(self, apps):
        self.cfg["blocked_apps"] = list(apps)
        self._save_active_profile()
        self._push_rules()

    def _on_whitelist_changed(self, whitelist):
        self.cfg["whitelist"] = list(whitelist)
        self._save_active_profile()
        self._push_rules()

    def _on_volume_changed(self, percent):
        self.cfg["volume"] = max(0, min(100, int(percent))) / 100.0
        self.audio.set_volume(self.cfg["volume"])
        self.save_timer.start()

    def _on_muted_toggled(self, muted):
        self.cfg["muted"] = bool(muted)
        self.audio.set_muted(self.cfg["muted"])
        save_config(self.cfg)

    def _on_pill_opacity_changed(self, percent):
        self.cfg["pill_opacity"] = max(35, min(100, int(percent))) / 100.0
        self.save_timer.start()

    def _refresh_tray_theme(self):
        if self.tray is not None:
            self.tray.setIcon(make_app_icon())
        for menu in (self.tray_menu, self.tray_profile_menu):
            if menu is not None:
                menu.setStyleSheet(theme.apply(TRAY_MENU_STYLE))
        self.lock.apply_accent()

    def _on_accent_changed(self, key):
        if key in theme.ACCENTS:
            theme.set_accent(key)
        self.cfg["accent"] = theme.current_accent()
        self.save_timer.start()
        self._refresh_tray_theme()

    def _on_background_changed(self, key):
        if key in theme.BACKGROUNDS:
            theme.set_background(key)
        self.cfg["background"] = theme.current_background()
        self.save_timer.start()
        self._refresh_tray_theme()

    def _on_language_changed(self, code):
        code = str(code or "es")
        if code not in ("es", "en"):
            code = "es"
        self.cfg["language"] = code
        save_config(self.cfg)

    def _on_daily_goal_changed(self, minutes):
        self.cfg["daily_goal_minutes"] = max(15, min(720, int(minutes)))
        save_config(self.cfg)
        self._show_stats()

    # ------------------------------------------------------------------ actualizaciones
    def _on_update_available(self, version, url):
        self.update_url = url or RELEASES_PAGE
        if version == self.cfg.get("dismissed_update"):
            return
        self.widget.set_update_available(version)
        if self.tray is not None and self._notified_update != version:
            self._notified_update = version
            self.tray.showMessage(
                "Focus",
                tr("Nueva versión {version} disponible. Abre Focus para descargarla.", version=version),
                QSystemTrayIcon.Information,
                8000,
            )

    def _on_update_download(self):
        QDesktopServices.openUrl(QUrl(self.update_url or RELEASES_PAGE))

    def _on_update_dismissed(self, version):
        self.cfg["dismissed_update"] = str(version or "")[:40]
        save_config(self.cfg)

    # ------------------------------------------------------------------ desbloqueo de emergencia
    def _on_emergency_unlock(self):
        # La pantalla de bloqueo ya se cerró; el descanso queda en pausa y el widget vuelve.
        self.tick_timer.stop()
        self.running = False
        self._refresh_widget()
        self.show_widget()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Focus")
    app.setWindowIcon(make_app_icon())
    app.setQuitOnLastWindowClosed(False)
    controller = AppController(app)

    def _on_signal(*_args):
        controller.quit()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError):
            pass
    # Qt bloquea el bucle en C++ y no atiende señales de Python; este temporizador
    # devuelve el control a Python cada 250 ms para procesar Ctrl+C.
    signal_timer = QTimer(app)
    signal_timer.setInterval(250)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start()

    exit_code = app.exec()
    signal_timer.stop()
    controller.quit()
    del controller
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
